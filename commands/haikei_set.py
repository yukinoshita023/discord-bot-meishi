"""
/haikei_set : 持っている背景の中から、メイシに使う背景を選ぶ。
入力欄には、その人が使える背景だけが候補に出る。
"""
import discord
from discord import app_commands

from features.backgrounds import (
    BACKGROUNDS,
    fetch_user_data,
    owned_background_ids,
    resolve_background_id,
    set_background,
)
from features.voice_card import create_voice_card


async def background_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    user_data = fetch_user_data(interaction.user.id)
    owned = owned_background_ids(interaction.user, user_data)
    in_use = resolve_background_id(interaction.user, user_data, has_debt=False)

    choices = []
    for bg_id in owned:
        name = BACKGROUNDS[bg_id]["name"]
        if current and current not in name:
            continue
        label = f"{name}（使用中）" if bg_id == in_use else name
        choices.append(app_commands.Choice(name=label, value=bg_id))
    return choices[:25]


async def setup(bot: discord.Client):
    @bot.tree.command(name="haikei_set", description="持っている背景の中から、メイシの背景を選びます")
    @app_commands.describe(background="使う背景（持っている背景が候補に出ます）")
    @app_commands.autocomplete(background=background_autocomplete)
    @app_commands.guild_only()
    async def haikei_set(interaction: discord.Interaction, background: str):
        user_data = fetch_user_data(interaction.user.id)
        owned = owned_background_ids(interaction.user, user_data)

        # 候補から選ばずに文字を打ち込まれることもあるので、名前でも受け付ける
        bg_id = background if background in BACKGROUNDS else next(
            (k for k in owned if BACKGROUNDS[k]["name"] == background), None)

        if bg_id not in owned:
            names = "、".join(BACKGROUNDS[k]["name"] for k in owned)
            await interaction.response.send_message(
                f"その背景は持っていません。\n今使える背景：{names}", ephemeral=True)
            return

        # 名刺の画像を作るのに数秒かかることがあるので、先に応答しておく
        await interaction.response.defer(ephemeral=True, thinking=True)
        set_background(interaction.user.id, bg_id)
        image = create_voice_card(interaction.user)
        await interaction.followup.send(
            f"背景を **{BACKGROUNDS[bg_id]['name']}** に変更しました。",
            file=discord.File(image, filename="meishi.png"),
            ephemeral=True,
        )
