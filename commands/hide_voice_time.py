import discord
from discord import app_commands
from firebase_config import db


def save_hide_voice_time(user_id: int, hide: bool):
    user_doc = db.collection("users").document(str(user_id))
    user_doc.set({
        "card_settings": {"hide_voice_time": hide}
    }, merge=True)


async def setup(bot: discord.Client):
    @bot.tree.command(name="hide_voice_time", description="メイシに表示する通話時間を隠すかどうかを設定します")
    @app_commands.describe(setting="通話時間を隠すか表示するかを選んでください")
    @app_commands.choices(
        setting=[
            app_commands.Choice(name="隠す", value=1),
            app_commands.Choice(name="表示する", value=0),
        ]
    )
    async def hide_voice_time(interaction: discord.Interaction, setting: app_commands.Choice[int]):
        hide = setting.value == 1
        save_hide_voice_time(interaction.user.id, hide)

        if hide:
            message = "メイシの通話時間を**非公開**にしました。（通話時間のバッジは一番下のランクで表示されます）"
        else:
            message = "メイシの通話時間を**表示する**ようにしました。"
        await interaction.response.send_message(message, ephemeral=True)
