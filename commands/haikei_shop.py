"""
メイシ背景ショップ。

管理課ロールの人が購入チャンネルで /haikei_shop_post を打つと、売っている背景ごとに
画像・値段・購入ボタン・プレビューボタンが付いたメッセージを出す。
ボタンは custom_id で背景を見分けるので、bot を再起動しても押せる。
"""
import io
import discord
from discord import app_commands
from PIL import Image

from features.backgrounds import (
    BACKGROUNDS,
    fetch_user_data,
    owned_background_ids,
    purchase_background,
    resolve_background_id,
    set_background,
    shop_background_ids,
)
from features.voice_card import create_voice_card

THUMBNAIL_WIDTH = 640

# /haikei_shop_post を打てるロール
SHOP_ADMIN_ROLE_ID = 946432769242845224


def make_thumbnail(bg_id: str) -> discord.File:
    """元画像は数 MB あるので、ショップに載せる用に縮小して JPEG にする"""
    image = Image.open(BACKGROUNDS[bg_id]["image"]).convert("RGB")
    height = int(image.height * THUMBNAIL_WIDTH / image.width)
    image = image.resize((THUMBNAIL_WIDTH, height), Image.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=85)
    buffer.seek(0)
    return discord.File(buffer, filename=f"{bg_id}.jpg")


async def send_card(interaction: discord.Interaction, content: str, background_override: str | None = None):
    """defer 済みの interaction に、本人にだけ見える名刺画像を送る"""
    image = create_voice_card(interaction.user, background_override)
    await interaction.followup.send(content, file=discord.File(image, filename="meishi.png"), ephemeral=True)


# --- 購入の確認（本人にだけ見えるメッセージ） ---

class ConfirmPurchaseView(discord.ui.View):
    def __init__(self, bg_id: str):
        super().__init__(timeout=120)
        self.bg_id = bg_id

    @discord.ui.button(label="購入する", style=discord.ButtonStyle.success)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        bg = BACKGROUNDS[self.bg_id]
        result, wp = purchase_background(interaction.user.id, self.bg_id)

        if result == "ok":
            message = f"**{bg['name']}** を購入して、メイシの背景に設定しました！（残り {wp:,}WP）"
        elif result == "already_owned":
            message = f"**{bg['name']}** はもう持っています。"
        elif result == "not_enough":
            message = f"WP が足りません。（必要 {bg['price']:,}WP / 所持 {wp:,}WP）"
        else:
            message = f"**{bg['name']}** は今は販売していません。"
        await interaction.response.edit_message(content=message, view=None)

    @discord.ui.button(label="やめる", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(content="購入をやめました。", view=None)


# --- 持っている背景から選ぶ（本人にだけ見えるメッセージ） ---

class BackgroundSelect(discord.ui.Select):
    def __init__(self, owned: list[str], current: str):
        options = [
            discord.SelectOption(label=BACKGROUNDS[bg_id]["name"], value=bg_id, default=(bg_id == current))
            for bg_id in owned[:25]
        ]
        super().__init__(placeholder="使う背景を選んでください", options=options)

    async def callback(self, interaction: discord.Interaction):
        bg_id = self.values[0]
        # 選んでから押すまでの間にロールが外れていることもあるので、もう一度確かめる
        if bg_id not in owned_background_ids(interaction.user, fetch_user_data(interaction.user.id)):
            await interaction.response.edit_message(content="その背景は今は使えません。", view=None)
            return

        set_background(interaction.user.id, bg_id)
        await interaction.response.edit_message(content=f"背景を **{BACKGROUNDS[bg_id]['name']}** に変更しました。", view=None)
        await interaction.followup.send("今のメイシです。", file=discord.File(create_voice_card(interaction.user), filename="meishi.png"), ephemeral=True)


class BackgroundSelectView(discord.ui.View):
    def __init__(self, owned: list[str], current: str):
        super().__init__(timeout=180)
        self.add_item(BackgroundSelect(owned, current))


# --- ショップのメッセージに付けるボタン（再起動しても押せる） ---

class BuyButton(discord.ui.DynamicItem[discord.ui.Button], template=r"haikei:buy:(?P<bg_id>[a-z_]+)"):
    def __init__(self, bg_id: str, row: int | None = None):
        bg = BACKGROUNDS.get(bg_id, {"name": bg_id, "price": 0})
        super().__init__(discord.ui.Button(
            label=f"{bg['name']}を購入（{bg.get('price', 0):,}WP）",
            style=discord.ButtonStyle.primary,
            custom_id=f"haikei:buy:{bg_id}",
            row=row,
        ))
        self.bg_id = bg_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["bg_id"])

    async def callback(self, interaction: discord.Interaction):
        if self.bg_id not in shop_background_ids():
            await interaction.response.send_message("この背景は今は販売していません。", ephemeral=True)
            return

        bg = BACKGROUNDS[self.bg_id]
        user_data = fetch_user_data(interaction.user.id)
        if self.bg_id in user_data.get("owned_backgrounds", {}):
            await interaction.response.send_message(
                f"**{bg['name']}** はもう持っています。「持っている背景から選ぶ」で設定できます。", ephemeral=True)
            return

        wp = user_data.get("points", {}).get("わくせい", 0)
        await interaction.response.send_message(
            f"**{bg['name']}** を **{bg['price']:,}WP** で購入しますか？（所持 {wp:,}WP）\n購入すると、そのままメイシの背景に設定されます。",
            view=ConfirmPurchaseView(self.bg_id),
            ephemeral=True,
        )


class PreviewButton(discord.ui.DynamicItem[discord.ui.Button], template=r"haikei:preview:(?P<bg_id>[a-z_]+)"):
    def __init__(self, bg_id: str, row: int | None = None):
        super().__init__(discord.ui.Button(
            label="プレビュー",
            style=discord.ButtonStyle.secondary,
            custom_id=f"haikei:preview:{bg_id}",
            row=row,
        ))
        self.bg_id = bg_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["bg_id"])

    async def callback(self, interaction: discord.Interaction):
        if self.bg_id not in shop_background_ids():
            await interaction.response.send_message("この背景は今は販売していません。", ephemeral=True)
            return
        # 名刺の画像を作るのに数秒かかることがあるので、先に応答しておく
        await interaction.response.defer(ephemeral=True, thinking=True)
        await send_card(interaction, f"**{BACKGROUNDS[self.bg_id]['name']}** にしたときのメイシです。", self.bg_id)


class OwnedButton(discord.ui.DynamicItem[discord.ui.Button], template=r"haikei:owned"):
    def __init__(self, row: int | None = None):
        super().__init__(discord.ui.Button(
            label="持っている背景から選ぶ",
            style=discord.ButtonStyle.success,
            custom_id="haikei:owned",
            row=row,
        ))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls()

    async def callback(self, interaction: discord.Interaction):
        user_data = fetch_user_data(interaction.user.id)
        owned = owned_background_ids(interaction.user, user_data)
        # 今メイシに使われている背景を、選択済みとして見せる
        current = resolve_background_id(interaction.user, user_data, has_debt=False)

        names = "、".join(BACKGROUNDS[bg_id]["name"] for bg_id in owned)
        await interaction.response.send_message(
            f"持っている背景：{names}",
            view=BackgroundSelectView(owned, current),
            ephemeral=True,
        )


def build_shop_view(bg_ids: list[str]) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    for row, bg_id in enumerate(bg_ids):
        view.add_item(BuyButton(bg_id, row=row))
        view.add_item(PreviewButton(bg_id, row=row))
    view.add_item(OwnedButton(row=len(bg_ids)))
    return view


async def setup(bot: discord.Client):
    bot.add_dynamic_items(BuyButton, PreviewButton, OwnedButton)

    @bot.tree.command(name="haikei_shop_post", description="このチャンネルにメイシ背景ショップのメッセージを出します（管理課用）")
    @app_commands.guild_only()
    async def haikei_shop_post(interaction: discord.Interaction):
        if not any(r.id == SHOP_ADMIN_ROLE_ID for r in interaction.user.roles):
            await interaction.response.send_message("このコマンドは管理課の人だけが使えます。", ephemeral=True)
            return

        # ボタンは 1 行に 1 背景、最後の行に「持っている背景から選ぶ」を置くので、売れるのは 4 つまで
        bg_ids = shop_background_ids()[:4]
        if not bg_ids:
            await interaction.response.send_message("今は売っている背景がありません。", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True, thinking=True)
        files = [make_thumbnail(bg_id) for bg_id in bg_ids]
        embeds = [
            discord.Embed(title=BACKGROUNDS[bg_id]["name"], description=f"{BACKGROUNDS[bg_id]['price']:,}WP", color=0xFFDC50)
            .set_image(url=f"attachment://{bg_id}.jpg")
            for bg_id in bg_ids
        ]
        await interaction.channel.send(
            "## 🎨 メイシ背景ショップ\n"
            "WP を使って、メイシの背景を購入できます。\n"
            "「プレビュー」で自分のメイシにしたときの見た目を確認できます（自分にだけ表示されます）。",
            embeds=embeds,
            files=files,
            view=build_shop_view(bg_ids),
        )
        await interaction.followup.send("ショップのメッセージを出しました。", ephemeral=True)
