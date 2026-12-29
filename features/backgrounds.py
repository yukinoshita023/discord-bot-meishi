"""
メイシの背景の一覧と、購入・所持・選択まわりの処理。

背景を増やすときは BACKGROUNDS に足す。
手に入れ方は次のどれか:
  - price が 0        : 誰でも使える
  - price が 1 以上   : WP で購入する
  - role_id がある    : そのロールを持っていれば使える（購入はできない）
"""
import discord
from firebase_admin import firestore
from google.cloud.firestore_v1.field_path import FieldPath
from firebase_config import db

GOLD_ROLE_ID = 1513536556323963110
RED_PLANET_ROLE_ID = 1543216546086785135

DEFAULT_BACKGROUND = "space"
RUINED_BACKGROUND = "ruined"

BACKGROUNDS = {
    "space": {
        "name": "宇宙",
        "image": "card-images/card-space.png",
        "brightness": 0.1,
        "price": 0,
    },
    "gold": {
        "name": "ゴールド",
        "image": "card-images/card-space-gold.png",
        "brightness": 0.2,
        "role_id": GOLD_ROLE_ID,
    },
    "red_planet": {
        "name": "赤い惑星",
        "image": "card-images/card-space-red.png",
        "brightness": 0.2,
        "role_id": RED_PLANET_ROLE_ID,
    },
    "city_at_dusk": {
        "name": "夕暮れの街",
        "image": "card-images/card-city-at-dusk.png",
        "brightness": 0.3,
        "price": 50000,
    },
    "grassland": {
        "name": "草原",
        "image": "card-images/card-grassland.png",
        "brightness": 0.3,
        "price": 50000,
    },
    "sea_of_clouds": {
        "name": "雲海",
        "image": "card-images/card-sea-of-clouds.png",
        "brightness": 0.3,
        "price": 50000,
    },
    # 借金がある人に強制で使う背景。購入・選択はできない
    "ruined": {
        "name": "ボロボロ",
        "image": "card-images/card-space-ruined.png",
        "brightness": 0.2,
        "hidden": True,
    },
}

# points の中の WP のフィールド。日本語なのでフィールドパスはバッククォートで囲む必要がある
WP_FIELD_PATH = FieldPath("points", "わくせい").to_api_repr()


def shop_background_ids() -> list[str]:
    """今ショップで売っている背景。日替わりにするときはここを変える"""
    return [bg_id for bg_id, bg in BACKGROUNDS.items() if bg.get("price", 0) > 0]


def fetch_user_data(user_id: int) -> dict:
    doc = db.collection("users").document(str(user_id)).get()
    return doc.to_dict() if doc.exists else {}


def owned_background_ids(member: discord.Member, user_data: dict) -> list[str]:
    """使える背景を BACKGROUNDS の順番で返す"""
    purchased = user_data.get("owned_backgrounds", {})
    role_ids = {r.id for r in getattr(member, "roles", [])}
    owned = []
    for bg_id, bg in BACKGROUNDS.items():
        if bg.get("hidden"):
            continue
        if "role_id" in bg:
            if bg["role_id"] in role_ids:
                owned.append(bg_id)
        elif bg.get("price", 0) == 0 or bg_id in purchased:
            owned.append(bg_id)
    return owned


def selected_background_id(user_data: dict) -> str | None:
    return user_data.get("card_settings", {}).get("background")


def resolve_background_id(member: discord.Member, user_data: dict, has_debt: bool) -> str:
    """名刺に使う背景の ID を決める"""
    if has_debt:
        return RUINED_BACKGROUND

    owned = owned_background_ids(member, user_data)
    selected = selected_background_id(user_data)
    if selected in owned:
        return selected

    # 選んでいない（または持っていない背景を選んでいる）人は、これまで通りロールで決める
    for bg_id in ("red_planet", "gold"):
        if bg_id in owned:
            return bg_id
    return DEFAULT_BACKGROUND


def resolve_background(member: discord.Member, user_data: dict, has_debt: bool, override: str | None = None) -> dict:
    """名刺に使う背景を返す。override はプレビュー用"""
    return BACKGROUNDS[override or resolve_background_id(member, user_data, has_debt)]


def set_background(user_id: int, bg_id: str):
    db.collection("users").document(str(user_id)).set({
        "card_settings": {"background": bg_id}
    }, merge=True)


@firestore.transactional
def _purchase_in_transaction(transaction, user_ref, bg_id: str, price: int):
    snapshot = user_ref.get(transaction=transaction)
    data = snapshot.to_dict() if snapshot.exists else {}
    wp = data.get("points", {}).get("わくせい", 0)

    if bg_id in data.get("owned_backgrounds", {}):
        return "already_owned", wp
    if wp < price:
        return "not_enough", wp

    remaining = wp - price
    transaction.update(user_ref, {
        WP_FIELD_PATH: remaining,
        f"owned_backgrounds.{bg_id}": firestore.SERVER_TIMESTAMP,
        "card_settings.background": bg_id,
    })
    return "ok", remaining


def purchase_background(user_id: int, bg_id: str) -> tuple[str, int]:
    """
    背景を購入して、そのまま使う背景に設定する。
    WP の確認と引き落としを 1 回のトランザクションで行う。
    戻り値は (結果, WP)。結果は ok / already_owned / not_enough / not_for_sale。
    WP は ok なら購入後の残り、それ以外は今の WP。
    """
    if bg_id not in shop_background_ids():
        return "not_for_sale", 0
    price = BACKGROUNDS[bg_id]["price"]
    user_ref = db.collection("users").document(str(user_id))
    return _purchase_in_transaction(db.transaction(), user_ref, bg_id, price)
