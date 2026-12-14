import socket
from unicodedata import category

from flask_socketio import SocketIO, join_room


from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate


from flask import (
    Flask, request, jsonify, render_template,
    session, redirect, url_for
)


import os
import json
import random
import re
import threading
from werkzeug.utils import secure_filename
import stripe
import time
import uuid
import threading
from datetime import date, datetime, timedelta

from flask_socketio import SocketIO, join_room, emit

from werkzeug.security import generate_password_hash, check_password_hash
FREE_SWIPE_LIMIT = 5
SWIPE_UNLOCK_COST = 50

COIN_PRODUCTS = {
    100: 160,
    500: 500,
    1000: 840,
    10000: 5800
}



SWIPE_DAILY_FILE = "swipe_daily.json"


import cloudinary
import cloudinary.uploader

cloudinary.config(
    cloud_name=os.environ.get(
        "CLOUDINARY_CLOUD_NAME"
    ),
    api_key=os.environ.get(
        "CLOUDINARY_API_KEY"
    ),
    api_secret=os.environ.get(
        "CLOUDINARY_API_SECRET"
    ),
    secure=True
)

def get_swipe_daily_data(user_id):
    today = date.today().isoformat()

    data = swipe_unlocks.get(user_id)

    if not data or data.get("date") != today:
        data = {
            "date": today,
            "extra_cards": 0
        }

        swipe_unlocks[user_id] = data
        save_json(SWIPE_UNLOCKS_FILE, swipe_unlocks)

    return data

def get_daily_swipe_count(user_id):
    today = date.today().isoformat()

    data = swipe_daily.get(user_id)

    if not data or data.get("date") != today:
        data = {
            "date": today,
            "count": 0
        }

        swipe_daily[user_id] = data
        save_json(SWIPE_DAILY_FILE, swipe_daily)

    return data

CPU_WAIT_SECONDS = 300
daifugo_rooms = {}

app = Flask(__name__)

# =========================
# Flask Secret Key
# =========================

app.secret_key = os.environ.get("FLASK_SECRET_KEY")

if not app.secret_key:
    raise RuntimeError(
        "FLASK_SECRET_KEY が設定されていません"
    )


# =========================
# PostgreSQL
# =========================

DATABASE_URL = os.environ.get("DATABASE_URL")

if not DATABASE_URL:
    raise RuntimeError(
        "DATABASE_URL が設定されていません"
    )

# 古い形式のURLにも対応
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace(
        "postgres://",
        "postgresql+psycopg://",
        1
    )
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace(
        "postgresql://",
        "postgresql+psycopg://",
        1
    )

app.config["SQLALCHEMY_DATABASE_URI"] = DATABASE_URL

app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
    "pool_pre_ping": True,
    "pool_recycle": 300
}
# DB初期化
db = SQLAlchemy(app)

migrate = Migrate(app, db)



# =========================
# Database Models
# =========================

class User(db.Model):
    __tablename__ = "users"

    id = db.Column(
        db.String(100),
        primary_key=True
    )

    password = db.Column(
        db.String(255),
        nullable=False
    )

    name = db.Column(
        db.String(100)
    )

    gender = db.Column(
        db.String(50)
    )

    age = db.Column(
        db.Integer
    )

    intro = db.Column(
        db.Text
    )

    photo_url = db.Column(
        db.Text
    )

    coins = db.Column(
        db.Integer,
        nullable=False,
        default=0
    )

    stars = db.Column(
        db.Integer,
        nullable=False,
        default=0
    )

    birthday = db.Column(
        db.String(20)
    )

    address = db.Column(
        db.String(255)
    )

    id_photo = db.Column(
        db.Text
    )

    verified = db.Column(
        db.Boolean,
        nullable=False,
        default=False
    )
    
    can_send_photo = db.Column(
            db.Boolean,
            nullable=False,
            default=False
        )

    first_purchase_used = db.Column(
    db.Boolean,
    nullable=False,
    default=False
)
    favorite_game = db.Column(
    db.String(50)
)

    login_time = db.Column(
    db.String(20)
)

    hexeve_rating = db.Column(
        db.Integer,
        nullable=False,
        default=1200
    )

    hexeve_wins = db.Column(
        db.Integer,
        nullable=False,
        default=0
    )

    hexeve_losses = db.Column(
        db.Integer,
        nullable=False,
        default=0
    )

    hexeve_peak_rating = db.Column(
        db.Integer,
        nullable=False,
        default=1200
    )

    hexeve_champion_count = db.Column(
        db.Integer,
        nullable=False,
        default=0
    )

class CoupleLink(db.Model):

    __tablename__ = "couple_links"


    id = db.Column(
        db.Integer,
        primary_key=True
    )


    # 必ずIDが小さい方をuser1にする
    user1_id = db.Column(
        db.String(100),
        db.ForeignKey("users.id"),
        nullable=False
    )


    # 必ずIDが大きい方をuser2にする
    user2_id = db.Column(
        db.String(100),
        db.ForeignKey("users.id"),
        nullable=False
    )


    # 2人のLINK値
    link_points = db.Column(
        db.Integer,
        nullable=False,
        default=0
    )


    # user1 → user2 が
    # 前回のLINK成立後にギフトを送ったか
    user1_gift_pending = db.Column(
        db.Boolean,
        nullable=False,
        default=False
    )


    # user2 → user1
    user2_gift_pending = db.Column(
        db.Boolean,
        nullable=False,
        default=False
    )


    __table_args__ = (

        db.UniqueConstraint(
            "user1_id",
            "user2_id",
            name="uq_couple_link_pair"
        ),

    )

COUPLE_LINK_LEVELS = {

    100: {
        "name": "LINK II",
        "unlock": "PAIR QUIZ"
    },

    500: {
        "name": "LINK III",
        "unlock": "ペア装飾"
    },

    1500: {
        "name": "LINK IV",
        "unlock": "HEART BATTLE"
    },

    5000: {
        "name": "LINK V",
        "unlock": "ペア称号"
    },

    10000: {
        "name": "ETERNAL LINK",
        "unlock": "SECRET GAME"
    }

}

class BoardPost(db.Model):
    __tablename__ = "board_posts"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    user_id = db.Column(
        db.String(100),
        nullable=False
    )

    user_name = db.Column(
        db.String(100)
    )

    photo_url = db.Column(
        db.Text
    )

    title = db.Column(
        db.String(200)
    )

    category = db.Column(
        db.String(20),
        nullable=False,
        default="normal"
    )

    content = db.Column(
        db.Text,
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow
    )



class StripePayment(db.Model):
    __tablename__ = "stripe_payments"

    session_id = db.Column(
        db.String(255),
        primary_key=True
    )

    user_id = db.Column(
        db.String(100),
        nullable=False
    )

    coin = db.Column(
        db.Integer,
        nullable=False
    )

    processed = db.Column(
        db.Boolean,
        nullable=False,
        default=False
    )

class Like(db.Model):
    __tablename__ = "likes"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    sender_id = db.Column(
        db.String(100),
        db.ForeignKey("users.id"),
        nullable=False
    )

    receiver_id = db.Column(
        db.String(100),
        db.ForeignKey("users.id"),
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        server_default=db.func.now(),
        nullable=False
    )

    __table_args__ = (
        db.UniqueConstraint(
            "sender_id",
            "receiver_id",
            name="uq_like_sender_receiver"
        ),
    )
class SwipeHistory(db.Model):
    __tablename__ = "swipe_histories"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    user_id = db.Column(
        db.String(100),
        db.ForeignKey("users.id"),
        nullable=False
    )

    target_user_id = db.Column(
        db.String(100),
        db.ForeignKey("users.id"),
        nullable=False
    )

    swipe_date = db.Column(
        db.Date,
        nullable=False,
        default=date.today
    )

    direction = db.Column(
        db.String(20),
        nullable=True
    )

    created_at = db.Column(
        db.DateTime,
        server_default=db.func.now(),
        nullable=False
    )

    __table_args__ = (

        db.UniqueConstraint(
            "user_id",
            "target_user_id",
            "swipe_date",
            name="uq_daily_swipe_user_target"
        ),

    )

class Gift(db.Model):

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    sender_id = db.Column(
        db.String(100),
        nullable=False
    )

    receiver_id = db.Column(
        db.String(100),
        nullable=False
    )

    gift_type = db.Column(
        db.String(50),
        nullable=False
    )

    coins = db.Column(
        db.Integer,
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        server_default=db.func.now()
    )


class SpeedRoom(db.Model):
    __tablename__ = "speed_rooms"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    room_code = db.Column(
        db.String(100),
        unique=True,
        nullable=False
    )

    status = db.Column(
        db.String(20),
        nullable=False,
        default="waiting"
    )

    player1_id = db.Column(
        db.String(100),
        db.ForeignKey("users.id"),
        nullable=False
    )

    player2_id = db.Column(
        db.String(100),
        db.ForeignKey("users.id"),
        nullable=True
    )

    go_time = db.Column(
        db.Float,
        nullable=True
    )

    created_at = db.Column(
        db.DateTime,
        server_default=db.func.now(),
        nullable=False
    )

    finished_at = db.Column(
        db.DateTime,
        nullable=True
    )

class SpeedResult(db.Model):
    __tablename__ = "speed_results"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    room_id = db.Column(
        db.Integer,
        db.ForeignKey("speed_rooms.id"),
        nullable=False
    )

    user_id = db.Column(
        db.String(100),
        db.ForeignKey("users.id"),
        nullable=False
    )

    reaction_time = db.Column(
        db.Float,
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        server_default=db.func.now(),
        nullable=False
    )

    __table_args__ = (
        db.UniqueConstraint(
            "room_id",
            "user_id",
            name="uq_speed_result_room_user"
        ),
    )   

class GeoRoom(db.Model):
    __tablename__ = "geo_rooms"

    id = db.Column(db.Integer, primary_key=True)

    room_code = db.Column(
        db.String(100),
        unique=True,
        nullable=False
    )

    status = db.Column(
        db.String(20),
        nullable=False,
        default="waiting"
    )

    player1_id = db.Column(
        db.String(100),
        db.ForeignKey("users.id"),
        nullable=False
    )

    player2_id = db.Column(
        db.String(100),
        db.ForeignKey("users.id"),
        nullable=True
    )

    location_index = db.Column(
        db.Integer,
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        server_default=db.func.now(),
        nullable=False
    )

    finished_at = db.Column(
        db.DateTime,
        nullable=True
    )


class GeoAnswer(db.Model):
    __tablename__ = "geo_answers"

    id = db.Column(db.Integer, primary_key=True)

    room_id = db.Column(
        db.Integer,
        db.ForeignKey("geo_rooms.id"),
        nullable=False
    )

    user_id = db.Column(
        db.String(100),
        db.ForeignKey("users.id"),
        nullable=False
    )

    guess_lat = db.Column(
        db.Float,
        nullable=False
    )

    guess_lng = db.Column(
        db.Float,
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        server_default=db.func.now(),
        nullable=False
    )

    __table_args__ = (
        db.UniqueConstraint(
            "room_id",
            "user_id",
            name="uq_geo_answer_room_user"
        ),
    )

class GomokuRoom(db.Model):
    __tablename__ = "gomoku_rooms"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    room_code = db.Column(
        db.String(100),
        unique=True,
        nullable=False
    )

    status = db.Column(
        db.String(20),
        nullable=False,
        default="waiting"
    )

    player1_id = db.Column(
        db.String(100),
        db.ForeignKey("users.id"),
        nullable=False
    )

    player2_id = db.Column(
        db.String(100),
        db.ForeignKey("users.id"),
        nullable=True
    )

    black_player_id = db.Column(
        db.String(100),
        db.ForeignKey("users.id"),
        nullable=True
    )

    white_player_id = db.Column(
        db.String(100),
        db.ForeignKey("users.id"),
        nullable=True
    )

    turn = db.Column(
        db.String(10),
        nullable=False,
        default="black"
    )

    board = db.Column(
        db.JSON,
        nullable=False
    )

    winner_id = db.Column(
        db.String(100),
        db.ForeignKey("users.id"),
        nullable=True
    )

    last_move_time = db.Column(
        db.Float,
        nullable=True
    )

    created_at = db.Column(
        db.DateTime,
        server_default=db.func.now(),
        nullable=False
    )

    finished_at = db.Column(
        db.DateTime,
        nullable=True
    )

class ChatMessage(db.Model):

    __tablename__ = "chat_messages"


    id = db.Column(
        db.Integer,
        primary_key=True
    )


    sender_id = db.Column(
        db.String(100),
        db.ForeignKey("users.id"),
        nullable=False
    )


    receiver_id = db.Column(
        db.String(100),
        db.ForeignKey("users.id"),
        nullable=False
    )


    message = db.Column(
        db.Text,
        nullable=True
    )


    photo_url = db.Column(
        db.Text,
        nullable=True
    )


    gift = db.Column(
        db.Boolean,
        nullable=False,
        default=False
    )


    is_read = db.Column(
        db.Boolean,
        nullable=False,
        default=False
    )


    created_at = db.Column(
        db.DateTime,
        server_default=db.func.now(),
        nullable=False
    )
    
class Mailbox(db.Model):
    __tablename__ = "mailboxes"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    receiver_id = db.Column(
        db.String(100),
        db.ForeignKey("users.id"),
        nullable=False
    )

    sender_id = db.Column(
        db.String(100),
        db.ForeignKey("users.id"),
        nullable=True
    )

    mail_type = db.Column(
        db.String(30),
        nullable=False,
        default="notification"
    )

    message = db.Column(
        db.Text,
        nullable=False
    )

    is_read = db.Column(
        db.Boolean,
        nullable=False,
        default=False
    )

    created_at = db.Column(
        db.DateTime,
        server_default=db.func.now(),
        nullable=False
    )

gomoku_rating = db.Column(
    db.Integer,
    nullable=False,
    default=1200
)

gomoku_wins = db.Column(
    db.Integer,
    nullable=False,
    default=0
)

gomoku_losses = db.Column(
    db.Integer,
    nullable=False,
    default=0
)

season_champion = db.Column(
    db.Integer,
    default=0
)

legend_count = db.Column(
    db.Integer,
    default=0
)

gomoku_peak_rating = db.Column(
    db.Integer,
    nullable=False,
    default=1200
)

gomoku_champion_count = db.Column(
    db.Integer,
    nullable=False,
    default=0
)

gomoku_legend = db.Column(
    db.Boolean,
    nullable=False,
    default=False
)

class GomokuSeason(db.Model):

    __tablename__ = "gomoku_seasons"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    season_name = db.Column(
        db.String(50)
    )

    winner_id = db.Column(
        db.String(100)
    )

    winner_rating = db.Column(
        db.Integer
    )

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow
    )

    winner_name = db.Column(
    db.String(100)
)

    season_1_champion = db.Column(
    db.Boolean,
    nullable=False,
    default=False
)

season_1_rank = db.Column(
    db.Integer,
    nullable=True
)



class HexeveRoom(db.Model):

    __tablename__ = "hexeve_rooms"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    room_code = db.Column(
        db.String(100),
        unique=True,
        nullable=False
    )

    status = db.Column(
        db.String(20),
        default="waiting"
    )

    player1_id = db.Column(
        db.String(100)
    )

    player2_id = db.Column(
        db.String(100)
    )

    turn = db.Column(
        db.String(20),
        default="blue"
    )

    round_number = db.Column(
        db.Integer,
        default=1
    )

    board = db.Column(
        db.JSON,
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        server_default=db.func.now()
    )

    hexeve_rating = db.Column(
    db.Integer,
    nullable=False,
    default=1200
)

hexeve_wins = db.Column(
    db.Integer,
    nullable=False,
    default=0
)

hexeve_losses = db.Column(
    db.Integer,
    nullable=False,
    default=0
)



class HexeveTile(db.Model):

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    room_id = db.Column(
        db.Integer
    )

    x = db.Column(
        db.Integer
    )

    y = db.Column(
        db.Integer
    )

    owner = db.Column(
        db.String(20)
    )

class HexeveUnit(db.Model):

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    room_id = db.Column(
        db.Integer
    )

    owner_id = db.Column(
        db.Integer
    )

    unit_type = db.Column(
        db.String(30)
    )

    x = db.Column(
        db.Integer
    )

    y = db.Column(
        db.Integer
    )

    hp = db.Column(
        db.Integer
    )


class HexeveCard(db.Model):

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    room_id = db.Column(
        db.Integer
    )

    user_id = db.Column(
        db.Integer
    )

    card_type = db.Column(
        db.String(30)
    )


class HexeveCardMaster(db.Model):

    __tablename__ = "hexeve_card_master"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    name = db.Column(
        db.String(100),
        nullable=False
    )

    image_file = db.Column(
        db.String(255),
        nullable=False
    )

    cost = db.Column(
        db.Integer,
        default=1
    )

    description = db.Column(
        db.Text
    )



class UserHexeveCard(db.Model):

    __tablename__ = "user_hexeve_cards"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    user_id = db.Column(
        db.String(100),
        db.ForeignKey("users.id")
    )

    card_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "hexeve_card_master.id"
        )
    )

    quantity = db.Column(
        db.Integer,
        default=1
    )

class HexeveShopItem(db.Model):

    __tablename__ = "hexeve_shop_items"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    name = db.Column(
        db.String(100)
    )

    coin_price = db.Column(
        db.Integer
    )

    reward_type = db.Column(
        db.String(50)
    )

    reward_value = db.Column(
        db.String(200)
    )

class HexeveSeason(db.Model):

    __tablename__ = "hexeve_seasons"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    season_name = db.Column(
        db.String(50)
    )

    start_date = db.Column(
        db.DateTime
    )

    end_date = db.Column(
        db.DateTime
    )

    champion_user_id = db.Column(
        db.String(100)
    )



class HexeveDeck(db.Model):

    __tablename__ = "hexeve_decks"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    user_id = db.Column(
        db.String(100),
        db.ForeignKey("users.id"),
        unique=True,
        nullable=False
    )

    card_names = db.Column(
        db.JSON,
        nullable=False,
        default=list
    )

    updated_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow
    )

class HexeveMatch(db.Model):

    __tablename__ = "hexeve_matches"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    player1_id = db.Column(
        db.String(100),
        db.ForeignKey("users.id"),
        nullable=False
    )

    player2_id = db.Column(
        db.String(100),
        db.ForeignKey("users.id"),
        nullable=False
    )

    turn = db.Column(
        db.Integer,
        nullable=False,
        default=1
    )

    current_player = db.Column(
        db.String(100)
    )

    board_state = db.Column(
        db.JSON,
        default=dict
    )

    unit_state = db.Column(
        db.JSON,
        default=list
    )

    player1_hand = db.Column(
        db.JSON,
        default=list
    )

    player2_hand = db.Column(
        db.JSON,
        default=list
    )

    player1_deck = db.Column(
        db.JSON,
        default=list
    )

    player2_deck = db.Column(
        db.JSON,
        default=list
    )

    player1_energy = db.Column(
        db.Integer,
        default=7
    )

    player2_energy = db.Column(
        db.Integer,
        default=7
    )

    flag_owner = db.Column(
        db.String(100)
    )

    flag_turns = db.Column(
        db.Integer,
        default=0
    )

    winner_id = db.Column(
        db.String(100)
    )

    status = db.Column(
        db.String(50),
        default="waiting"
    )

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow
    )

    match_code = db.Column(
    db.String(50),
    unique=True
)

# ======================
# HEXEVE CARD DATA
# ======================

HEXEVE_CARDS = {

    "archer": {

        "name": "アーチャー",

        "image": "archer.png",

        "cost": 1,

        "hp": 70,

        "attack": 25,

        "move": 1,

        "range": 5,

        "attack_type": "straight",
        "summon_sickness": True,
        "description":
        "直線5マス以内を攻撃可能。障害物越し不可。"
    },

    "swordsman": {
        "name": "ソードマン",
        "cost": 1,
        "hp": 100,
        "attack": 35,
        "move": 1,
        "range": 1,
        "summon_sickness": True,
        "description": "標準的な前衛ユニット"
    },



    "knight": {
        "name": "ナイト",
        "cost": 2,
        "hp": 140,
        "attack": 40,
        "move": 2,
        "range": 1,
        "summon_sickness": True,
        "description": "移動後も攻撃可能"
    },

    "assassin": {
        "name": "アサシン",
        "cost": 2,
        "hp": 80,
        "attack": 55,
        "move": 2,
        "range": 1,
        "summon_sickness": True,
        "description": "背後攻撃で+20ダメージ"
    },

    "healer": {
        "name": "ヒーラー",
        "cost": 2,
        "hp": 90,
        "attack": 10,
        "move": 1,
        "range": 2,
        "heal": 30,
        "summon_sickness": True,
        "description": "味方1体を30回復"
    },

    "golem": {
        "name": "ゴーレム",
        "cost": 3,
        "hp": 220,
        "attack": 50,
        "move": 1,
        "range": 1,
        "damage_reduction": 20,
        "summon_sickness": True,
        "description": "受けるダメージ20%軽減"
    },

    "frost_lancer": {
        "name": "フロストランサー",
        "cost": 3,
        "hp": 110,
        "attack": 45,
        "move": 2,
        "range": 2,
        "freeze_turns": 1,
        "summon_sickness": True,
        "description": "攻撃対象を1ターン移動不能"
    },

    "wizard": {
        "name": "ウィザード",
        "cost": 3,
        "hp": 75,
        "attack": 60,
        "move": 1,
        "range": 4,
        "splash": 20,
        "summon_sickness": True,
        "description": "周囲1マスに20ダメージ"
    },

    "dragon": {
        "name": "ドラゴン",
        "cost": 5,
        "hp": 300,
        "attack": 80,
        "move": 2,
        "range": 2,
        "flying": True,
        "summon_sickness": True,
        "description": "飛行。障害物を無視"
    },

    "phoenix": {
        "name": "フェニックス",
        "cost": 5,
        "hp": 220,
        "attack": 70,
        "move": 2,
        "range": 2,
        "revive_hp": 100,
        "summon_sickness": True,
        "description": "撃破時に一度だけ復活"
    },

    "fire": {
        "name": "ファイア",
        "cost": 1,
        "damage": 40,
        "spell": True,
        "description": "敵1体に40ダメージ"
    },

    "windcutter": {
        "name": "ウィンドカッター",
        "cost": 1,
        "damage": 35,
        "range": 3,
        "spell": True,
        "description": "直線3マスに35ダメージ"
    },

    "fireball": {
        "name": "ファイアボール",
        "cost": 2,
        "damage": 70,
        "spell": True,
        "description": "敵1体に70ダメージ"
    },

    "ice_lance": {
        "name": "アイスランス",
        "cost": 2,
        "damage": 50,
        "freeze_turns": 1,
        "spell": True,
        "description": "50ダメージ＋1ターン凍結"
    },

    "armor_break": {
        "name": "アーマーブレイク",
        "cost": 2,
        "spell": True,
        "duration": 2,
        "description": "防御効果を2ターン無効化"
    },

    "lightning": {
        "name": "ライトニング",
        "cost": 3,
        "damage": 80,
        "range": 5,
        "spell": True,
        "description": "直線5マスへ80ダメージ"
    },

    "darkness": {
        "name": "ダークネス",
        "cost": 3,
        "spell": True,
        "duration": 2,
        "attack_down": 15,
        "description": "敵全体ATK-15"
    },

    "meteor": {
        "name": "メテオ",
        "cost": 5,
        "damage": 120,
        "area": 3,
        "spell": True,
        "description": "3×3範囲へ120ダメージ"
    }

    ,
"territory_break": {
    "name": "領土突破",
    "image": "raigekitoppa.png",
    "cost": 3,
    "spell": True,
    "description": "敵領地1マスを中立地へ戻す"
},

"territory_capture": {
    "name": "領土奪取",
    "image": "ryoudodassyu.png",
    "cost": 4,
    "spell": True,
    "description": "敵領地1マスを自領地へ変更"
},

"barricade": {
    "name": "バリケード",
    "image": "barike-do.png",
    "cost": 2,
    "spell": True,
    "wall_hp": 100,
    "description": "HP100の障害物を生成"
},

"ice_wall": {
    "name": "氷の壁",
    "image": "koorinokabe.png",
    "cost": 3,
    "spell": True,
    "wall_hp": 120,
    "freeze_turns": 1,
    "description": "敵の移動を妨害する壁"
},

"full_domination": {
    "name": "全面制圧",
    "image": "zenhouseiatu.png",
    "cost": 6,
    "spell": True,
    "description": "周囲の中立地と敵領地を自陣化"
},

"territory_expand": {
    "name": "領土拡大",
    "image": "ryoudokakudai.png",
    "cost": 3,
    "spell": True,
    "description": "隣接する中立地3マスを占領"
},

"area_control": {
    "name": "エリアコントロール",
    "image": "eriakontoro-ru.png",
    "cost": 4,
    "spell": True,
    "duration": 3,
    "description": "指定エリアの支配力を強化"
},

"time_stop": {
    "name": "時間停止",
    "image": "jikanteisi.png",
    "cost": 5,
    "spell": True,
    "duration": 1,
    "description": "敵ユニットを1ターン行動不能"
},

"end_domain": {
    "name": "終焉の領域",
    "image": "syuuennnoryouiki.png",
    "cost": 7,
    "damage": 150,
    "area": 5,
    "spell": True,
    "description": "広範囲へ大ダメージ"
},

"forest_wall": {
    "name": "森の壁",
    "image": "morinokabe.png",
    "cost": 2,
    "spell": True,
    "length": 3,
    "wall_type": "forest",
    "description": "指定した横3マスに森の障壁を設置する。通常移動では通過できない"
},

"stone_set": {
    "name": "石の設置",
    "image": "isinosetti.png",
    "cost": 2,
    "spell": True,
    "hp": 50,
    "wall_type": "stone",
    "description": "指定した1マスにHP50の石を設置する"
},

"dragon_breath": {
    "name": "龍王の息吹",
    "image": "ryuuounoibuki.png",
    "cost": 5,
    "spell": True,
    "damage": 45,
    "range": 5,
    "burn_turns": 3,
    "description": "直線状の敵に45ダメージを与え、対象マスを3ターン炎上状態にする"
},

"gravity_chain": {
    "name": "重力の鎖",
    "image": "juuryokunokusari.png",
    "cost": 4,
    "spell": True,
    "range": 3,
    "duration": 1,
    "description": "指定範囲内の敵キャラクターを1ターン移動不能にする"
},

"trap": {
    "name": "トラップ",
    "image": "torappu.png",
    "cost": 2,
    "spell": True,
    "trap_damage": 25,
    "trap_stop": True,
    "hidden": True,
    "description": "指定したマスに隠し罠を設置する。敵が踏むと25ダメージを受け移動が終了する"
},

"earthquake": {
    "name": "大地の揺らぎ",
    "image": "daitinoyuragi.png",
    "cost": 4,
    "spell": True,
    "damage": 15,
    "cross_range": 5,
    "destroy_obstacle": True,
    "description": "指定した十字5マスの範囲内の障害物を破壊し、敵キャラクターに15ダメージを与える"
},

"fire_wall": {
    "name": "炎の壁",
    "image": "honoonokabe.png",
    "cost": 3,
    "spell": True,
    "damage": 20,
    "duration": 3,
    "description": "通過時20ダメージ"
},



}

HEXEVE_CONFIG = {

    # マップ
    "board_width": 7,
    "board_height": 7,

    # 初期領地
    "starting_rows": 2,

    # 旗
    "flag_x": 3,
    "flag_y": 3,

    # 占領条件
    "flag_capture_turns": 2,

    # デッキ
    "deck_size": 10,

    # 初期手札
    "starting_hand": 5,

    # ドロー
    "draw_per_turn": 1,

    # コスト
    "start_energy": 7,
    "energy_recovery": 1,
    "max_energy": 10,

    # ターン制限
    "max_turns": 15,

    # 召喚酔い
    "summon_sickness": True
}

HEXEVE_UNIT_TEMPLATE = {

    "owner": None,

    "card_id": None,

    "hp": 0,

    "x": 0,
    "y": 0,

    "can_move": False,

    "can_attack": False,

    "summoned_turn": 0
}

HEX_DIRECTIONS = [

    (1, 0),
    (-1, 0),

    (0, 1),
    (0, -1),

    (1, -1),
    (-1, 1)

]

def create_empty_board(
    player1_id,
    player2_id
):

    board = []

    for y in range(7):

        row = []

        for x in range(7):

            territory = "neutral"

            if y <= 1:

                territory = player1_id

            elif y >= 5:

                territory = player2_id

            row.append({

                "x": x,

                "y": y,

                "territory":
                territory,

                "unit": None,

                "flag":
                (
                    x == 3
                    and
                    y == 3
                )

            })

        board.append(
            row
        )

    return board


def build_starting_deck(card_ids):

    deck = card_ids[:]

    random.shuffle(deck)

    return deck

def draw_starting_hand(deck):

    hand = []

    for _ in range(5):

        if deck:

            hand.append(
                deck.pop(0)
            )

    return hand





def update_flag_control(
    match_data
):

    center_x = 3
    center_y = 3

    for unit in match_data["units"]:

        if (
            unit["x"] ==
            center_x and

            unit["y"] ==
            center_y
        ):

            if (
                match_data[
                    "flag_owner"
                ]
                ==
                unit["owner"]
            ):

                match_data[
                    "flag_turns"
                ] += 1

            else:

                match_data[
                    "flag_owner"
                ] = unit["owner"]

                match_data[
                    "flag_turns"
                ] = 1

import random


def create_hexeve_match(

    
    player1_id,
    player2_id,
    player1_deck,
    player2_deck
):

    deck1 = player1_deck.copy()
    deck2 = player2_deck.copy()

    random.shuffle(deck1)
    random.shuffle(deck2)

    hand1 = []
    hand2 = []

    for _ in range(5):

        if deck1:
            hand1.append(
                deck1.pop(0)
            )

        if deck2:
            hand2.append(
                deck2.pop(0)
            )

    board = create_empty_board(player1_id, player2_id)

    match = HexeveMatch(

        match_code=generate_match_code(),

        player1_id=player1_id,

        player2_id=player2_id,

        current_player=player1_id,

        turn=1,

        board_state=board,

        unit_state=[],

        player1_hand=hand1,

        player2_hand=hand2,

        player1_deck=deck1,

        player2_deck=deck2,

        player1_energy=7,

        player2_energy=7,

        status="active"
    )

    db.session.add(match)

    db.session.commit()

    return match

def count_territory(
    board,
    territory
):

    total = 0

    for row in board:

        for tile in row:

            if (
                tile["territory"]
                ==
                territory
            ):

                total += 1

    return total  

def check_flag_victory(
    match
):

    if (
        match.flag_turns >=
        HEXEVE_CONFIG[
            "flag_capture_turns"
        ]
    ):

        return match.flag_owner

    return None

def check_turn_limit(
    match
):

    if (
        match.turn <
        HEXEVE_CONFIG[
            "max_turns"
        ]
    ):
        return None

    board = match.board_state

    p1 = count_territory(
        board,
        "player1"
    )

    p2 = count_territory(
        board,
        "player2"
    )

    if p1 > p2:
        return match.player1_id

    if p2 > p1:
        return match.player2_id

    return match.flag_owner

def check_elimination(
    units,
    player_id
):

    alive = False

    for unit in units:

        if (
            unit["owner"]
            ==
            player_id
        ):

            alive = True
            break

    return not alive

def get_hex_neighbors(x, y):

    directions = [

        (1, 0),
        (-1, 0),

        (0, 1),
        (0, -1),

        (1, -1),
        (-1, 1)

    ]

    neighbors = []

    for dx, dy in directions:

        nx = x + dx
        ny = y + dy

        if (
            0 <= nx < 7 and
            0 <= ny < 7
        ):

            neighbors.append(
                (nx, ny)
            )

    return neighbors

def get_tile(
    board,
    x,
    y
):

    return board[y][x]

def can_summon_unit(
    board,
    owner,
    x,
    y
):

    tile = get_tile(
        board,
        x,
        y
    )

    # 既に埋まっている
    if tile["unit"]:

        return False

    neighbors = get_hex_neighbors(
        x,
        y
    )

    for nx, ny in neighbors:

        neighbor_tile = get_tile(
            board,
            nx,
            ny
        )

        if (
            neighbor_tile[
                "territory"
            ]
            ==
            owner
        ):

            return True

    return False

def capture_tile(
    board,
    owner,
    x,
    y
):

    board[y][x][
        "territory"
    ] = owner



def deal_damage(
    attacker,
    defender
):

    damage = HEXEVE_CARDS[
        attacker["card_id"]
    ]["attack"]

    # ゴーレム軽減
    defender_card = (
        HEXEVE_CARDS[
            defender["card_id"]
        ]
    )

    if (
        "damage_reduction"
        in defender_card
    ):

        reduction = (
            defender_card[
                "damage_reduction"
            ]
        )

        damage = int(
            damage *
            (
                100 - reduction
            ) / 100
        )

    defender["hp"] -= damage

    return damage

def battle(
    attacker,
    defender
):

    result = {

        "attacker_damage": 0,

        "defender_damage": 0,

        "attacker_dead": False,

        "defender_dead": False

    }

    result[
        "attacker_damage"
    ] = deal_damage(
        attacker,
        defender
    )

    if defender["hp"] <= 0:

        result[
            "defender_dead"
        ] = True

        return result

    result[
        "defender_damage"
    ] = deal_damage(
        defender,
        attacker
    )

    if attacker["hp"] <= 0:

        result[
            "attacker_dead"
        ] = True

    return result

def find_adjacent_enemies(
    unit,
    units
):

    enemies = []

    neighbors = get_hex_neighbors(

        unit["x"],

        unit["y"]
    )

    for other in units:

        if (
            other["owner"]
            ==
            unit["owner"]
        ):
            continue

        if (
            other["x"],
            other["y"]
        ) in neighbors:

            enemies.append(
                other
            )

    return enemies

def resolve_auto_battles(
    units
):

    for unit in units:

        enemies = (
            find_adjacent_enemies(
                unit,
                units
            )
        )

        for enemy in enemies:

            battle(
                unit,
                enemy
            )

def hex_distance(
    x1,
    y1,
    x2,
    y2
):

    return max(

        abs(x1 - x2),

        abs(y1 - y2),

        abs(
            (x1 + y1)
            -
            (x2 + y2)
        )

    )

def can_move_to(
    unit,
    board,
    x,
    y
):

    if not unit[
        "can_move"
    ]:
        return False

    card = HEXEVE_CARDS[
        unit["card_id"]
    ]

    move_range = card[
        "move"
    ]

    distance = hex_distance(

        unit["x"],
        unit["y"],

        x,
        y
    )

    if distance > move_range:

        return False

    tile = board[y][x]

    if tile["unit"]:

        return False

    return True

def move_unit(
    unit,
    board,
    x,
    y
):

    if not can_move_to(
        unit,
        board,
        x,
        y
    ):
        return False

    old_x = unit["x"]
    old_y = unit["y"]

    board[
        old_y
    ][
        old_x
    ][
        "unit"
    ] = None

    unit["x"] = x
    unit["y"] = y

    board[
        y
    ][
        x
    ][
        "unit"
    ] = unit

    capture_tile(

        board,

        unit["owner"],

        x,
        y
    )

    unit[
        "can_move"
    ] = False

    return True

def end_turn(
    match
):

    winner = (
        process_end_of_turn(
            match
        )
    )

    if winner:

        return winner

    if (
        match.current_player
        ==
        match.player1_id
    ):

        match.current_player = (
            match.player2_id
        )

    else:

        match.current_player = (
            match.player1_id
        )

        match.turn += 1

    start_turn(
        match
    )

    finish_match(
        match
    )

    return None

def is_straight_line(
    x1,
    y1,
    x2,
    y2
):

    dx = x2 - x1
    dy = y2 - y1

    return (

        dx == 0 or

        dy == 0 or

        dx + dy == 0

    )

def can_archer_attack(
    attacker,
    target,
    board
):

    if not is_straight_line(

        attacker["x"],
        attacker["y"],

        target["x"],
        target["y"]

    ):

        return False

    distance = hex_distance(

        attacker["x"],
        attacker["y"],

        target["x"],
        target["y"]

    )

    if distance > 5:

        return False

    return True

def ranged_attack(
    attacker,
    target
):

    damage = HEXEVE_CARDS[
        attacker["card_id"]
    ]["attack"]

    target["hp"] -= damage

    return damage

def remove_dead_units(
    units,
    board
):

    dead_units = []

    for unit in units:

        if unit["hp"] <= 0:

            if handle_phoenix(unit):
                continue

            dead_units.append(
                unit
            )

    for unit in dead_units:

        board[
            unit["y"]
        ][
            unit["x"]
        ][
            "unit"
        ] = None

        units.remove(
            unit
        )

def handle_phoenix(
    unit
):

    if unit["card_id"] != "phoenix":

        return False

    if unit.get(
        "revived",
        False
    ):
        return False

    unit["hp"] = 100

    unit["revived"] = True

    return True

def update_frozen_units(
    units
):

    for unit in units:

        if unit.get(
            "freeze_turns",
            0
        ) > 0:

            unit[
                "freeze_turns"
            ] -= 1

            unit[
                "can_move"
            ] = False

        else:

            unit[
                "can_move"
            ] = True



    

def create_unit(
    card_id,
    owner,
    x,
    y,
    current_turn
):

    card = HEXEVE_CARDS[
        card_id
    ]

    return {

        "owner": owner,

        "card_id": card_id,

        "hp": card["hp"],

        "x": x,
        "y": y,

        "can_move": False,

        "can_attack": False,

        "summoned_turn":
        current_turn,

        "freeze_turns": 0,

        "revived": False
    }

def summon_unit(
    match,
    owner,
    card_id,
    x,
    y
):

    board = match.board_state

    units = match.unit_state

    if not can_summon_unit(
        board,
        owner,
        x,
        y
    ):
        return False

    card = HEXEVE_CARDS[
        card_id
    ]

    if owner == match.player1_id:
        if match.player1_energy < card["cost"]:
            return False

        match.player1_energy -= card["cost"]
        remove_card_from_hand(
            match.player1_hand,
            card_id
        )
    else:
        if match.player2_energy < card["cost"]:
            return False

        match.player2_energy -= card["cost"]
        remove_card_from_hand(
            match.player2_hand,
            card_id
        )
        

    

    unit = create_unit(

        card_id,

        owner,

        x,
        y,

        match.turn

    )

    units.append(unit)

    board[y][x][
        "unit"
    ] = unit

    capture_tile(
        board,
        owner,
        x,
        y
    )

    match.board_state = board
    match.unit_state = units

    return True

def remove_card_from_hand(
    hand,
    card_id
):

    if card_id in hand:

        hand.remove(card_id)

        return True

    return False

def draw_card(
    hand,
    deck
):

    if len(deck) == 0:

        return

    hand.append(
        deck.pop(0)
    )

def refresh_units(
    units,
    current_turn
):

    for unit in units:

        if (
            unit["summoned_turn"]
            <
            current_turn
        ):

            unit["can_move"] = True

            unit["can_attack"] = True



def start_turn(
    match
):

    if (
        match.current_player
        ==
        match.player1_id
    ):

        draw_card(
            match.player1_hand,
            match.player1_deck
        )

        match.player1_energy = min(

            match.player1_energy + 1,

            HEXEVE_CONFIG[
                "max_energy"
            ]

        )

    else:

        draw_card(
            match.player2_hand,
            match.player2_deck
        )

        match.player2_energy = min(

            match.player2_energy + 1,

            HEXEVE_CONFIG[
                "max_energy"
            ]

        )

    refresh_units(

        match.unit_state,

        match.turn

    )

    update_frozen_units(

        match.unit_state

    )

def damage_unit(
    target,
    damage
):

    target["hp"] -= damage

    if target["hp"] < 0:

        target["hp"] = 0

def cast_fire(
    caster,
    target
):

    damage_unit(
        target,
        40
    )

def cast_fireball(
    caster,
    target
):

    damage_unit(
        target,
        70
    )

def cast_ice_lance(
    caster,
    target
):

    damage_unit(
        target,
        50
    )

    target[
        "freeze_turns"
    ] = 1

def cast_armor_break(
    target
):

    target[
        "armor_break_turns"
    ] = 2

def cast_darkness(
    units,
    enemy_owner
):

    for unit in units:

        if (
            unit["owner"]
            ==
            enemy_owner
        ):

            unit[
                "attack_down_turns"
            ] = 2

def cast_windcutter(
    target
):

    damage_unit(
        target,
        35
    )

def cast_lightning(
    target
):

    damage_unit(
        target,
        80
    )

def cast_meteor(
    center_x,
    center_y,
    units
):

    for unit in units:

        if (

            abs(
                unit["x"]
                -
                center_x
            )
            <= 1

            and

            abs(
                unit["y"]
                -
                center_y
            )
            <= 1

        ):

            damage_unit(
                unit,
                120
            )

def count_player_units(
    units,
    owner
):

    count = 0

    for unit in units:

        if (
            unit["owner"]
            ==
            owner
        ):

            count += 1

    return count

def count_territory(
    board,
    territory_owner
):

    total = 0

    for row in board:

        for tile in row:

            if (
                tile[
                    "territory"
                ]
                ==
                territory_owner
            ):

                total += 1

    return total



def check_winner(
    match
):

    units = match.unit_state

    board = match.board_state

    p1_units = count_player_units(

        units,

        match.player1_id

    )

    p2_units = count_player_units(

        units,

        match.player2_id

    )

    # 全滅

    if p1_units == 0:

        return match.player2_id

    if p2_units == 0:

        return match.player1_id

    # ターン終了

    if (

        match.turn
        >=
        HEXEVE_CONFIG[
            "max_turns"
        ]

    ):

        p1_territory = count_territory(

            board,

            match.player1_id

        )

        p2_territory = count_territory(

            board,

            match.player2_id

        )

        if p1_territory > p2_territory:

            return match.player1_id

        if p2_territory > p1_territory:

            return match.player2_id

        return match.flag_owner

    return None

def finish_match(
    match
):

    winner = check_winner(
        match
    )

    if not winner:

        return False

    match.winner_id = winner

    match.status = "finished"

    emit_match_finished(
    match
)


    db.session.commit()

    emit_match_update(
    match
)

    return True

def save_match(
    match
):

    db.session.add(
        match
    )

    db.session.commit()

HEXEVE_THEME = {

    "player_color":
    "#4A6FA5",

    "enemy_color":
    "#A54848",

    "neutral_color":
    "#C9B27C",

    "flag_color":
    "#D8B44A",

    "background":
    "ancient_kingdom"
}

def update_flag_control(
    match
):

    units = match.unit_state

    flag_unit = None

    for unit in units:

        if (
            unit["x"] == 3 and
            unit["y"] == 3
        ):

            flag_unit = unit
            break

    if not flag_unit:

        match.flag_owner = None

        match.flag_turns = 0

        return

    owner = flag_unit["owner"]

    if match.flag_owner == owner:

        match.flag_turns += 1

    else:

        match.flag_owner = owner

        match.flag_turns = 1

def has_flag_control(
    match
):

    return (

        match.flag_owner is not None

        and

        match.flag_turns >= 2

    )

@app.route(
    "/hexeve_play/<int:match_id>"
)
def hexeve_play(
    match_id
):

    user_id = session.get(
        "user_id"
    )

    if not user_id:

        return redirect(
            url_for("top")
        )

    match = (
        HexeveMatch.query
        .get_or_404(
            match_id
        )
    )

    state = get_match_state(

        match,

        user_id

    )

    return render_template(

        "hexeve_play.html",

        match=match,

        state=state

    )


# =========================
# Socket.IO
# =========================

socketio = SocketIO(
    app,
    async_mode="threading",
    logger=True,
    engineio_logger=True
)

# =========================
# HEXEVE SOCKETS
# =========================

@socketio.on(
    "join_hexeve"
)
def join_hexeve(
    data
):

    match_id = data.get(
        "match_id"
    )

    if not match_id:
        return

    room = (
        f"hexeve_{match_id}"
    )

    join_room(room)

def emit_match_update(
    match
):

    room = (
        f"hexeve_{match.id}"
    )

    socketio.emit(

        "board_update",

        {

            "match_id":
            match.id,

            "turn":
            match.turn,

            "current_player":
            match.current_player,

            "winner":
            match.winner_id,

            "status":
            match.status

        },

        room=room

    )

def emit_match_finished(
    match
):

    room = (
        f"hexeve_{match.id}"
    )

    socketio.emit(

        "match_finished",

        {

            "winner":
            match.winner_id

        },

        room=room

    )

hexeve_queue = []


@socketio.on(
    "join_hexeve_queue"
)
def join_hexeve_queue():

    user_id = session.get(
        "user_id"
    )

    if not user_id:
        return

    if user_id in hexeve_queue:
        return

    hexeve_queue.append(
        user_id
    )

    print(
        "QUEUE:",
        hexeve_queue
    )

    if len(
        hexeve_queue
    ) >= 2:

        player1 = (
            hexeve_queue.pop(0)
        )

        player2 = (
            hexeve_queue.pop(0)
        )

        match = (
            create_hexeve_match(

                player1,

                player2,

                [],
                []

            )
        )

        socketio.emit(

            "match_found",

            {

                "match_id":
                match.id,

                "player1":
                player1,

                "player2":
                player2

            }

        )



HEXEVE_THEME = {

    "background":
    "ancient_kingdom",

    "board":
    "royal_battlefield",

    "player_color":
    "#4A6FA5",

    "enemy_color":
    "#9B3D3D",

    "neutral_color":
    "#BFA76A",

    "flag_color":
    "#FFD700"
}

def build_hand_data(
    hand
):

    cards = []

    for card_id in hand:

        card = HEXEVE_CARDS[
            card_id
        ]

        cards.append({

            "id":
            card_id,

            "name":
            card["name"],

            "cost":
            card["cost"],

            "image":
            card.get(
                "image",
                f"{card_id}.png"
            )

        })

    return cards

def build_unit_data(
    units
):

    data = []

    for unit in units:

        card = HEXEVE_CARDS[
            unit["card_id"]
        ]

        data.append({

            "owner":
            unit["owner"],

            "card_id":
            unit["card_id"],

            "name":
            card["name"],

            "hp":
            unit["hp"],

            "x":
            unit["x"],

            "y":
            unit["y"]

        })

    return data

# -------------------------
# Stripe設定

# -------------------------
# -------------------------
# Stripe設定
# -------------------------

STRIPE_SECRET_KEY = os.environ.get("STRIPE_SECRET_KEY")

STRIPE_WEBHOOK_SECRET = os.environ.get(
    "STRIPE_WEBHOOK_SECRET"
)
BASE_URL = os.environ.get(
    "BASE_URL",
    "http://127.0.0.1:5000"
)


if not STRIPE_SECRET_KEY:
    raise RuntimeError(
        "STRIPE_SECRET_KEY が設定されていません"
    )

stripe.api_key = STRIPE_SECRET_KEY

# -------------------------
# 永続保存ファイル
# -------------------------
USERS_FILE = "users.json"
CHATS_FILE = "chats.json"
BOARDS_FILE = "boards.json"
MAILBOXES_FILE = "mailboxes.json"
SWIPE_HISTORY_FILE = "swipe_history.json"
SWIPE_UNLOCKS_FILE = "swipe_unlocks.json"

def load_json(path, default):
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return default


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=4)

STRIPE_PAYMENTS_FILE = "stripe_payments.json"

users = load_json(USERS_FILE, {})
chats = load_json(CHATS_FILE, {})
boards = load_json(BOARDS_FILE, [])
mailboxes = load_json(MAILBOXES_FILE, {})
swipe_history = load_json(SWIPE_HISTORY_FILE, {})
swipe_unlocks = load_json(SWIPE_UNLOCKS_FILE, {})
swipe_daily = load_json(SWIPE_DAILY_FILE, {})
stripe_payments = load_json(STRIPE_PAYMENTS_FILE, {})
# -------------------------
# 画像アップロード設定
# -------------------------
UPLOAD_FOLDER = "static/uploads"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif"}


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


# -------------------------
# トランプ画像読み込み
# -------------------------
def load_card_images():
    card_dir = "static/cards"
    if not os.path.exists(card_dir):
        return []

    files = os.listdir(card_dir)
    cards = []

    pattern = re.compile(
        r"card_(spades|hearts|diamonds|clubs)_(A|J|Q|K|10|[0-9]{2})",
        re.IGNORECASE
    )

    for f in files:
        m = pattern.search(f)
        if not m:
            continue

        suit_raw = m.group(1).lower()
        num_raw = m.group(2).upper()

        suit_map = {
            "spades": "spade",
            "hearts": "heart",
            "diamonds": "diamond",
            "clubs": "club"
        }
        suit = suit_map.get(suit_raw, suit_raw)

        if num_raw in ["A", "J", "Q", "K", "10"]:
            num = num_raw
        else:
            num = str(int(num_raw))

        value_table = {
            "3": 3, "4": 4, "5": 5, "6": 6,
            "7": 7, "8": 8, "9": 9, "10": 10,
            "J": 11, "Q": 12, "K": 13, "A": 14,
            "2": 15
        }
        if num not in value_table:
            continue

        cards.append({
            "suit": suit,
            "num": num,
            "img": f"/static/cards/{f}",
            "value": value_table[num]
        })

    return cards


def check_bind(field):
    """場の最後のカードが縛りを発生させるカードなら、そのマークを返す。"""
    if not field:
        return None

    last = field[-1]
    if last.get("num") == "5":
        return last.get("suit")

    return None

def get_player_state(
    match,
    player_id
):

    if player_id == match.player1_id:

        return {

            "hand":
            match.player1_hand,

            "energy":
            match.player1_energy,

            "deck_count":
            len(
                match.player1_deck
            )

        }

    return {

        "hand":
        match.player2_hand,

        "energy":
        match.player2_energy,

        "deck_count":
        len(
            match.player2_deck
        )

    }

def build_board_state(
    match
):

    board_data = []

    for row in match.board_state:

        row_data = []

        for tile in row:

            row_data.append({

                "x":
                tile["x"],

                "y":
                tile["y"],

                "territory":
                tile["territory"],

                "flag":
                tile["flag"],

                "has_unit":
                tile["unit"]
                is not None

            })

        board_data.append(
            row_data
        )

    return board_data

def get_match_state(
    match,
    player_id
):

    player = get_player_state(
        match,
        player_id
    )

    return {

    "match_id":
    match.id,

    "turn":
    match.turn,

    "current_player":
    match.current_player,

    "board":
    build_board_state(
        match
    ),

    "units":
    build_unit_data(
        match.unit_state
    ),

    "hand":
    build_hand_data(
        player["hand"]
    ),

    "energy":
    player["energy"],

    "deck_count":
    player["deck_count"],

    "territory":
    get_territory_count(
        match
    ),

    "flag_owner":
    match.flag_owner,

    "winner":
    match.winner_id,

    "status":
    match.status

}

@app.route(
    "/api/hexeve_match/<int:match_id>"
)
def get_hexeve_match(
    match_id
):

    match = (
        HexeveMatch.query.get_or_404(
            match_id
        )
    )

    player_id = session.get(
        "user_id"
    )

    return jsonify(

        get_match_state(
            match,
            player_id
        )

    )

def process_end_of_turn(
    match
):

    units = match.unit_state

    board = match.board_state

    resolve_auto_battles(
        units
    )

    remove_dead_units(
        units,
        board
    )

    update_flag_control(
        match
    )

    winner = check_winner(
        match
    )

    if winner:

        match.winner_id = winner

        match.status = (
            "finished"
        )

        return winner

    return None

import uuid

@app.route(
    "/api/hexeve/summon",
    methods=["POST"]
)
def api_hexeve_summon():

    data = request.json

    match_id = data.get(
        "match_id"
    )

    card_id = data.get(
        "card_id"
    )

    x = data.get("x")
    y = data.get("y")

    match = (
        HexeveMatch.query
        .get_or_404(match_id)
    )

    owner = session.get(
        "user_id"
    )

    success = summon_unit(

        match,

        owner,

        card_id,

        x,

        y

    )

    if success:

        db.session.commit()

        emit_match_update(
            match
        )

    return jsonify({

        "success":
        success

    })

@app.route(
    "/api/hexeve/move",
    methods=["POST"]
)
def api_hexeve_move():

    data = request.json

    match_id = data.get(
        "match_id"
    )

    unit_x = data.get(
        "unit_x"
    )

    unit_y = data.get(
        "unit_y"
    )

    target_x = data.get(
        "target_x"
    )

    target_y = data.get(
        "target_y"
    )

    match = (
        HexeveMatch.query
        .get_or_404(match_id)
    )

    moved = False

    for unit in match.unit_state:

        if (

            unit["x"] == unit_x

            and

            unit["y"] == unit_y

        ):

            moved = move_unit(

                unit,

                match.board_state,

                target_x,

                target_y

            )

            break

    if moved:

        db.session.commit()

        emit_match_update(
            match
        )

    return jsonify({

        "success":
        moved

    })

@app.route(
    "/api/hexeve/end_turn",
    methods=["POST"]
)
def api_hexeve_end_turn():

    data = request.json

    match = (
        HexeveMatch.query
        .get_or_404(
            data["match_id"]
        )
    )

    winner = end_turn(
        match
    )

    db.session.commit()

    emit_match_update(
        match
    )

    return jsonify({

        "success": True,

        "winner": winner

    })


def generate_match_code():

    return str(
        uuid.uuid4()
    )[:8]

HEXEVE_BOARD = {

    "terrain": {

        "player":
        "royal_blue",

        "enemy":
        "crimson_red",

        "neutral":
        "ancient_stone"

    },

    "flag": {

        "x": 3,

        "y": 3,

        "theme":
        "golden_banner"

    }

}

def get_move_tiles(
    unit,
    board
):

    possible_tiles = []

    move_range = HEXEVE_CARDS[
        unit["card_id"]
    ]["move"]

    for y in range(7):

        for x in range(7):

            tile = board[y][x]

            if tile["unit"]:

                continue

            distance = hex_distance(

                unit["x"],
                unit["y"],

                x,
                y

            )

            if distance <= move_range:

                possible_tiles.append({

                    "x": x,
                    "y": y

                })

    return possible_tiles

def get_attack_targets(
    attacker,
    units,
    board
):

    targets = []

    card = HEXEVE_CARDS[
        attacker["card_id"]
    ]

    attack_range = card.get(
        "range",
        1
    )

    for target in units:

        if (
            target["owner"]
            ==
            attacker["owner"]
        ):
            continue

        distance = hex_distance(

            attacker["x"],
            attacker["y"],

            target["x"],
            target["y"]

        )

        if distance > attack_range:
            continue

        if (
            attacker["card_id"]
            ==
            "archer"
        ):

            if not can_archer_attack(
                attacker,
                target,
                board
            ):
                continue

        targets.append(
            target
        )

    return targets

def get_territory_count(
    match
):

    player1 = count_territory(

        match.board_state,

        match.player1_id

    )

    player2 = count_territory(

        match.board_state,

        match.player2_id

    )

    return {

        "player1": player1,

        "player2": player2

    }


# -------------------------
# トップ
# -------------------------
@app.route("/")
def top():
    return render_template("top.html")


# -------------------------
# 新規登録
# -------------------------
@app.route("/register_page")
def register_page():
    return render_template("register_page.html")

@app.route("/register", methods=["POST"])
def register():

    user_id = request.form.get("user_id", "").strip()
    password = request.form.get("password", "")
    name = request.form.get("name", "").strip()

    gender = request.form.get("gender", "")
    birthday = request.form.get("birthday", "")
    address = request.form.get("address", "")
    intro = request.form.get("intro", "")
    favorite_game = request.form.get("favorite_game","")

    login_time = request.form.get(
    "login_time",
    ""
)
    # -------------------------
    # 入力チェック
    # -------------------------

    if not user_id:
        return "ユーザーIDを入力してください", 400

    if not password:
        return "パスワードを入力してください", 400

    if not name:
        return "名前を入力してください", 400


    # -------------------------
    # ID重複チェック
    # -------------------------

    existing_user = db.session.get(
        User,
        user_id
    )

    if existing_user:
        return "そのユーザーIDは既に使用されています", 409


    # -------------------------
    # パスワードをハッシュ化
    # -------------------------

    password_hash = generate_password_hash(
        password
    )


    # -------------------------
    # DB用ユーザー作成
    # -------------------------

    new_user = User(
        id=user_id,
        password=password_hash,
        name=name,
        gender=gender,
        birthday=birthday,
        address=address,
        intro=intro,
        favorite_game=favorite_game,
        login_time=login_time,
        coins=0,
        stars=0,
        verified=False
    )


    try:

        db.session.add(new_user)

        db.session.commit()


    except Exception as e:

        db.session.rollback()

        print(
            "ユーザー登録DBエラー:",
            str(e)
        )

        return "ユーザー登録に失敗しました", 500


    # -------------------------
    # ログイン状態にする
    # -------------------------

    session["user_id"] = user_id


    return redirect(
        url_for("home")
    )


# -------------------------
# ログイン
# -------------------------
@app.route("/login_page")
def login_page():
    return render_template("login_page.html")

@app.route("/login", methods=["POST"])
def login():

    user_id = request.form.get(
        "user_id",
        ""
    ).strip()

    password = request.form.get(
        "password",
        ""
    )

    # -------------------------
    # 入力チェック
    # -------------------------

    if not user_id or not password:
        return "ユーザーIDとパスワードを入力してください", 400


    # -------------------------
    # PostgreSQLからユーザー取得
    # -------------------------

    try:

        db.session.remove()

        user = db.session.get(
            User,
            user_id
        )

    except Exception as e:

        print(
            "LOGIN DB ERROR:",
            str(e)
        )

        return (
            "データベース接続エラー",
            500
        )


    # -------------------------
    # ユーザー存在チェック
    # -------------------------

    if not user:
        return "ユーザーIDまたはパスワードが違います", 401


    # -------------------------
    # パスワード確認
    # -------------------------

    if not check_password_hash(
        user.password,
        password
    ):
        return "ユーザーIDまたはパスワードが違います", 401


    # -------------------------
    # ログイン成功
    # -------------------------

    session["user_id"] = user.id

    return redirect(
        url_for("home")
    )


# -------------------------
# ホーム
# -------------------------
@app.route("/home")
def home():

    user_id = session.get(
        "user_id"
    )

    if not user_id:

        return redirect(
            url_for("top")
        )


    current_user = db.session.get(
        User,
        user_id
    )


    if not current_user:

        session.pop(
            "user_id",
            None
        )

        return redirect(
            url_for("top")
        )


    today = date.today()


    # =====================================
    # 今日すでにスワイプした相手
    # =====================================

    swiped_ids = db.session.execute(

        db.select(
            SwipeHistory.target_user_id
        )
        .where(
            SwipeHistory.user_id
            == user_id,

            SwipeHistory.swipe_date
            == today
        )

    ).scalars().all()


    # =====================================
    # 今日まだスワイプしていないユーザー
    # =====================================

    query = (
        db.select(User)
        .where(
            User.id != user_id
        )
    )


    if swiped_ids:

        query = query.where(
            User.id.notin_(
                swiped_ids
            )
        )


    filtered_users = db.session.execute(
        query
    ).scalars().all()


    return render_template(
        "home.html",

        user=current_user,

        filtered_users=
            filtered_users
    )

# -------------------------
# スワイプ用 次のユーザー
# -------------------------
@app.route(
    "/swipe/record",
    methods=["POST"]
)
def swipe_record():

    user_id = session.get(
        "user_id"
    )


    if not user_id:

        return jsonify({
            "success": False,
            "message":
                "ログインしてください"
        }), 401


    user = db.session.get(
        User,
        user_id
    )


    if not user:

        return jsonify({
            "success": False,
            "message":
                "ユーザーが見つかりません"
        }), 404


    payload = request.get_json(
        silent=True
    ) or {}


    target_user_id = (
        payload.get(
            "target_user_id"
        )
        or
        payload.get(
            "user_id"
        )
        or
        payload.get(
            "target_id"
        )
    )


    direction = (
        payload.get(
            "direction"
        )
        or
        payload.get(
            "action"
        )
        or
        ""
    )


    if not target_user_id:

        return jsonify({
            "success": False,
            "message":
                "スワイプ相手が指定されていません"
        }), 400


    if target_user_id == user_id:

        return jsonify({
            "success": False,
            "message":
                "自分自身はスワイプできません"
        }), 400


    target = db.session.get(
        User,
        target_user_id
    )


    if not target:

        return jsonify({
            "success": False,
            "message":
                "相手ユーザーが存在しません"
        }), 404


    today = date.today()


    # =====================================
    # 今日すでにスワイプ済みか
    # =====================================

    existing = db.session.execute(

        db.select(
            SwipeHistory
        )
        .where(
            SwipeHistory.user_id
            == user_id,

            SwipeHistory.target_user_id
            == target_user_id,

            SwipeHistory.swipe_date
            == today
        )

    ).scalar_one_or_none()


    if existing:

        return jsonify({
            "success": True,
            "already_swiped": True,
            "message":
                "すでに本日スワイプ済みです"
        })


    # =====================================
    # 今日の利用枚数
    # =====================================

    used_count = db.session.execute(

        db.select(
            db.func.count(
                SwipeHistory.id
            )
        )
        .where(
            SwipeHistory.user_id
            == user_id,

            SwipeHistory.swipe_date
            == today
        )

    ).scalar_one()


    unlock_data = get_swipe_daily_data(
        user_id
    )


    extra_cards = unlock_data.get(
        "extra_cards",
        0
    )


    limit = (
        FREE_SWIPE_LIMIT
        +
        extra_cards
    )


    if used_count >= limit:

        return jsonify({
            "success": False,
            "locked": True,
            "count":
                used_count,
            "limit":
                limit,
            "coins":
                user.coins
        })


    # =====================================
    # DBへ保存
    # =====================================

    history = SwipeHistory(

        user_id=user_id,

        target_user_id=
            target_user_id,

        swipe_date=
            today,

        direction=
            direction
    )


    try:

        db.session.add(
            history
        )

        db.session.commit()


    except Exception as e:

        db.session.rollback()


        print(
            "SWIPE HISTORY ERROR:",
            str(e)
        )


        return jsonify({
            "success": False,
            "message":
                "スワイプ履歴の保存に失敗しました"
        }), 500


    new_count = (
        used_count + 1
    )


    locked = (
        new_count >= limit
    )


    return jsonify({

        "success":
            True,

        "locked":
            locked,

        "count":
            new_count,

        "limit":
            limit,

        "coins":
            user.coins
    })

@app.route("/swipe/next")
def swipe_next():

    user_id = session.get(
        "user_id"
    )


    if not user_id:

        return jsonify({
            "success": False,
            "message":
                "ログインしてください"
        }), 401


    current_user = db.session.get(
        User,
        user_id
    )


    if not current_user:

        return jsonify({
            "success": False,
            "message":
                "ユーザーが見つかりません"
        }), 404


    today = date.today()


    # =====================================
    # 今日の解放枚数
    # =====================================

    daily_data = get_swipe_daily_data(
        user_id
    )


    extra_cards = daily_data.get(
        "extra_cards",
        0
    )


    allowed_count = (
        FREE_SWIPE_LIMIT
        +
        extra_cards
    )


    # =====================================
    # 今日スワイプ済みの相手
    # =====================================

    swiped_ids = db.session.execute(

        db.select(
            SwipeHistory.target_user_id
        )
        .where(
            SwipeHistory.user_id
            == user_id,

            SwipeHistory.swipe_date
            == today
        )

    ).scalars().all()


    viewed_count = len(
        swiped_ids
    )


    # =====================================
    # 今日の上限
    # =====================================

    if viewed_count >= allowed_count:

        return jsonify({
            "success": False,

            "locked": True,

            "message":
                "本日のカード上限に達しました",

            "cost":
                SWIPE_UNLOCK_COST,

            "coins":
                current_user.coins
        })


    # =====================================
    # 自分以外を取得
    # =====================================

    query = (
        db.select(User)
        .where(
            User.id != user_id
        )
    )


    # =====================================
    # 今日スワイプ済みを除外
    # =====================================

    if swiped_ids:

        query = query.where(
            User.id.notin_(
                swiped_ids
            )
        )


    candidates = db.session.execute(
        query
    ).scalars().all()


    # =====================================
    # 候補なし
    # =====================================

    if not candidates:

        return jsonify({
            "success": False,

            "locked": False,

            "message":
                "今日は表示できるユーザーがもういません"
        })


    selected_user = random.choice(
        candidates
    )


    return jsonify({

        "success": True,

        "user": {

            "id":
                selected_user.id,

            "name":
                selected_user.name,

            "age":
                selected_user.age,

            "gender":
                selected_user.gender,

            "address":
                selected_user.address,

            "intro":
                selected_user.intro,

            "photo_url":
                selected_user.photo_url
        },

        "viewed":
            viewed_count,

        "limit":
            allowed_count
    })

@app.route(
    "/swipe/unlock",
    methods=["POST"]
)
def swipe_unlock():

    user_id = session.get(
        "user_id"
    )

    if not user_id:

        return jsonify({
            "success": False,
            "message":
                "ログインしてください"
        }), 401

    user = db.session.get(
        User,
        user_id
    )

    if not user:

        return jsonify({
            "success": False,
            "message":
                "ユーザーが見つかりません"
        }), 404

    coins = user.coins or 0

    if coins < SWIPE_UNLOCK_COST:

        return jsonify({
            "success": False,
            "message":
                "コインが足りません",
            "coins": coins
        })

    try:

        user.coins = (
            coins
            - SWIPE_UNLOCK_COST
        )

        daily_data = (
            get_swipe_daily_data(
                user_id
            )
        )

        daily_data[
            "extra_cards"
        ] = (
            daily_data.get(
                "extra_cards",
                0
            )
            + 1
        )

        swipe_unlocks[
            user_id
        ] = daily_data

        db.session.commit()

        save_json(
            SWIPE_UNLOCKS_FILE,
            swipe_unlocks
        )

    except Exception as e:

        db.session.rollback()

        print(
            "スワイプ解放エラー:",
            str(e)
        )

        return jsonify({
            "success": False,
            "message":
                "処理に失敗しました"
        }), 500

    return jsonify({
        "success": True,
        "message":
            "カードを1枚解放しました",
        "coins":
            user.coins
    })
# =========================
# メールボックス
# =========================
# ==========================================
# メールボックス
# PostgreSQL版
# ==========================================

@app.route("/mailbox")
def mailbox():

    user_id = session.get(
        "user_id"
    )

    if not user_id:

        return redirect(
            url_for("top")
        )


    # ======================================
    # ユーザー確認
    # ======================================

    current_user = db.session.get(
        User,
        user_id
    )


    if not current_user:

        session.pop(
            "user_id",
            None
        )

        return redirect(
            url_for("top")
        )


    # ======================================
    # 30日より古いメールを削除
    # ======================================

    cutoff_date = (
        datetime.utcnow()
        - timedelta(days=30)
    )


    try:

        old_mails = (
            db.session.execute(

                db.select(
                    Mailbox
                )

                .where(
                    Mailbox.receiver_id
                    == user_id
                )

                .where(
                    Mailbox.created_at
                    < cutoff_date
                )

            )
            .scalars()
            .all()
        )


        for mail in old_mails:

            db.session.delete(
                mail
            )


        if old_mails:

            db.session.commit()


    except Exception as e:

        db.session.rollback()

        print(
            "MAILBOX DELETE ERROR:",
            str(e)
        )


    # ======================================
    # 自分宛てのメールを取得
    # 新しい順
    # ======================================

    user_mails = (
        db.session.execute(

            db.select(
                Mailbox
            )

            .where(
                Mailbox.receiver_id
                == user_id
            )

            .order_by(
                Mailbox.created_at.desc()
            )

        )
        .scalars()
        .all()
    )


    # ======================================
    # 未読件数
    # ======================================

    unread_count = (
        db.session.execute(

            db.select(
                db.func.count(
                    Mailbox.id
                )
            )

            .where(
                Mailbox.receiver_id
                == user_id
            )

            .where(
                Mailbox.is_read.is_(False)
            )

        )
        .scalar()
        or 0
    )


    return render_template(
        "mailbox.html",

        mails=
            user_mails,

        unread_count=
            unread_count,

        user=
            current_user
    )

@app.route(
    "/mailbox/read/<int:mail_id>",
    methods=["POST"]
)
def mailbox_read(mail_id):

    user_id = session.get(
        "user_id"
    )

    if not user_id:

        return jsonify({
            "success": False,
            "message": "ログインしてください"
        }), 401


    # ======================================
    # メール取得
    # ======================================

    mail = db.session.get(
        Mailbox,
        mail_id
    )


    if not mail:

        return jsonify({
            "success": False,
            "message": "メールが見つかりません"
        }), 404


    # ======================================
    # 自分宛てのメールか確認
    # ======================================

    if mail.receiver_id != user_id:

        return jsonify({
            "success": False,
            "message": "このメールを操作できません"
        }), 403


    # ======================================
    # 既読処理
    # ======================================

    if not mail.is_read:

        mail.is_read = True

        try:

            db.session.commit()

        except Exception as e:

            db.session.rollback()

            print(
                "MAIL READ ERROR:",
                str(e)
            )

            return jsonify({
                "success": False,
                "message": "既読処理に失敗しました"
            }), 500


    return jsonify({
        "success": True,
        "mail_id": mail.id
    })

# -------------------------
# LIKE
# -------------------------
# ==========================================
# LIKE
# PostgreSQL版
# ==========================================
@app.route("/like/<partner>")
def like(partner):

    user_id = session.get("user_id")

    if not user_id:
        return jsonify({
            "success": False,
            "message": "ログインしてください"
        }), 401


    # 自分自身にはいいねできない
    if user_id == partner:
        return jsonify({
            "success": False,
            "message": "自分自身にはいいねできません"
        }), 400


    # ユーザー取得
    current_user = db.session.get(
        User,
        user_id
    )

    partner_user = db.session.get(
        User,
        partner
    )


    if not current_user:
        return jsonify({
            "success": False,
            "message": "ユーザーが見つかりません"
        }), 404


    if not partner_user:
        return jsonify({
            "success": False,
            "message": "相手ユーザーが見つかりません"
        }), 404


    try:

        # ==================================
        # 自分 → 相手 のLIKE確認
        # ==================================

        existing_like = (
            db.session.execute(
                db.select(Like)
                .where(
                    Like.sender_id == user_id,
                    Like.receiver_id == partner
                )
            )
            .scalars()
            .first()
        )


        # ==================================
        # 新規LIKE
        # ==================================

        if not existing_like:

            new_like = Like(
                sender_id=user_id,
                receiver_id=partner
            )

            db.session.add(
                new_like
            )


            # ==============================
            # 相手へLIKE通知
            # ==============================

            like_mail = Mailbox(
                receiver_id=partner,
                sender_id=user_id,
                mail_type="like",
                message=(
                    f"{current_user.name}さんから"
                    "いいねが届きました"
                ),
                is_read=False
            )

            db.session.add(
                like_mail
            )


        # ==================================
        # 相手 → 自分 のLIKE確認
        # ==================================

        reverse_like = (
            db.session.execute(
                db.select(Like)
                .where(
                    Like.sender_id == partner,
                    Like.receiver_id == user_id
                )
            )
            .scalars()
            .first()
        )


        matched = (
            reverse_like is not None
        )


        # ==================================
        # 相互いいね成立
        # ==================================

        if matched:

            # 自分側に同じマッチ通知があるか確認
            my_match_exists = (
                db.session.execute(
                    db.select(Mailbox)
                    .where(
                        Mailbox.receiver_id == user_id,
                        Mailbox.sender_id == partner,
                        Mailbox.mail_type == "match"
                    )
                )
                .scalars()
                .first()
            )


            # 相手側に同じマッチ通知があるか確認
            partner_match_exists = (
                db.session.execute(
                    db.select(Mailbox)
                    .where(
                        Mailbox.receiver_id == partner,
                        Mailbox.sender_id == user_id,
                        Mailbox.mail_type == "match"
                    )
                )
                .scalars()
                .first()
            )


            # 自分へのマッチ通知
            if not my_match_exists:

                my_match_mail = Mailbox(
                    receiver_id=user_id,
                    sender_id=partner,
                    mail_type="match",
                    message=(
                        f"{partner_user.name}さんと"
                        "マッチしました！"
                        "チャットが解禁されました"
                    ),
                    is_read=False
                )

                db.session.add(
                    my_match_mail
                )


            # 相手へのマッチ通知
            if not partner_match_exists:

                partner_match_mail = Mailbox(
                    receiver_id=partner,
                    sender_id=user_id,
                    mail_type="match",
                    message=(
                        f"{current_user.name}さんと"
                        "マッチしました！"
                        "チャットが解禁されました"
                    ),
                    is_read=False
                )

                db.session.add(
                    partner_match_mail
                )


        # ==================================
        # PostgreSQLへ保存
        # ==================================

        db.session.commit()


        # ==================================
        # 相互いいね成立ならチャットURL返却
        # ==================================

        if matched:

            chat_url = url_for(
                "chat_room",
                partner=partner
            )

            return jsonify({
                "success": True,
                "matched": True,
                "message": "マッチング成立！",
                "chat_url": chat_url
            })


        # ==================================
        # まだ相互いいねではない
        # ==================================

        return jsonify({
            "success": True,
            "matched": False,
            "message": "いいねを送りました"
        })


    except Exception as e:

        db.session.rollback()

        print(
            "LIKE DB ERROR:",
            str(e)
        )

        return jsonify({
            "success": False,
            "message": "いいね処理に失敗しました"
        }), 500


# -------------------------
# プロフィール
# -------------------------
@app.route("/profile")
def profile():

    user_id = session.get(
        "user_id"
    )

    if not user_id:
        return redirect(
            url_for("top")
        )

    user = db.session.get(
        User,
        user_id
    )

    if not user:
        session.pop(
            "user_id",
            None
        )

        return redirect(
            url_for("top")
        )

    return render_template(
        "profile.html",
        user=user
    )

# ==========================
# テスト用
# ==========================

@app.route("/profile_edit_page")
def profile_edit_page():

    user_id = session.get(
        "user_id"
    )

    if not user_id:
        return redirect(
            url_for("top")
        )

    user = db.session.get(
        User,
        user_id
    )

    if not user:
        return redirect(
            url_for("top")
        )

    return render_template(
        "profile_edit_page.html",
        user=user
    )

    
@app.route(
    "/profile_view/<int:user_id>"
)
def profile_view(user_id):

    user = User.query.get_or_404(
        user_id
    )

    return render_template(
        "profile_view.html",
        user=user
    )

@app.route(
    "/profile_edit",
    methods=["POST"]
)
def profile_edit():

    user_id = session.get(
        "user_id"
    )

    if not user_id:
        return redirect(
            url_for("top")
        )

    user = db.session.get(
        User,
        user_id
    )

    if not user:
        return redirect(
            url_for("top")
        )

    user.name = request.form.get(
        "name"
    )

    user.address = request.form.get(
        "address"
    )

    user.intro = request.form.get(
        "intro"
    )

    photo = request.files.get(
        "photo"
    )

    if photo and photo.filename:
        upload_result = (
            cloudinary.uploader.upload(
                photo,
                folder="kogame_profiles"
            )
        )

        user.photo_url = (
            upload_result["secure_url"]
        )

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        print(
            "プロフィール更新エラー:",
            str(e)
        )

        return (
            "プロフィール更新に失敗しました",
            500
        )

    return render_template(
        "profile_edit_result.html",
        user=user
    )





# -------------------------
# チャット一覧
# -------------------------
# -------------------------
# チャット一覧
# -------------------------
# チャット一覧
# -------------------------
@app.route("/chat_page")
def chat_page():

    user_id = session.get("user_id")

    if not user_id:
        return redirect(
            url_for("top")
        )

    current_user = db.session.get(
        User,
        user_id
    )

    if not current_user:
        session.pop(
            "user_id",
            None
        )
        return redirect(
            url_for("top")
        )

    messages = (
        ChatMessage.query
        .filter(
            (ChatMessage.sender_id == user_id)
            |
            (ChatMessage.receiver_id == user_id)
        )
        .order_by(
            ChatMessage.created_at.desc()
        )
        .all()
    )

    partners = {}

    for msg in messages:

        if msg.sender_id == user_id:
            partner_id = msg.receiver_id
        else:
            partner_id = msg.sender_id

        if partner_id not in partners:
            partners[partner_id] = msg

    partner_users = {}

    for partner_id in partners.keys():

        user = db.session.get(
            User,
            partner_id
        )

        if user:
            partner_users[
                partner_id
            ] = user

    return render_template(
        "chat_page.html",
        partners=partners,
        users=partner_users
    )


# -------------------------
# SocketIO: チャットルーム入室
# -------------------------
# -------------------------
# SocketIO: チャットルーム入室
# -------------------------
@socketio.on("join_room")
def handle_join_room(data):

    user_id = session.get("user_id")

    if not user_id:
        return

    room = str(user_id)

    join_room(room)

    print(
        "SocketIO room参加:",
        room
    )


# -------------------------
# チャットルーム
# -------------------------
@app.route("/chat_room/<partner>", methods=["GET", "POST"])
def chat_room(partner):

    user_id = session.get("user_id")

    if not user_id:
        return redirect(url_for("top"))

    # PostgreSQLから取得
    current_user = db.session.get(User, user_id)
    partner_user = db.session.get(User, partner)

    if not current_user:
        session.pop("user_id", None)
        return redirect(url_for("top"))

    if not partner_user:
        return "相手ユーザーが存在しません", 404

    # 既読処理
    for msg in chats.get(user_id, []):
        if (
            msg.get("partner") == partner
            and msg.get("sender") != user_id
        ):
            msg["is_read"] = True

    save_json(CHATS_FILE, chats)

    # -------------------------
    # メッセージ送信
    # -------------------------
    if request.method == "POST":

        message = request.form.get("message")
        photo = request.files.get("photo")

        if not message and not (photo and photo.filename):
            return jsonify({
                "error": "メッセージまたは写真を入力してください"
            }), 400

        if (current_user.coins or 0) < 30:
            return jsonify({
                "error": "コイン不足（30必要）"
            }), 403

        photo_url = None

        try:
            if photo and allowed_file(photo.filename):

                filename = secure_filename(photo.filename)

                save_path = os.path.join(
                    app.config["UPLOAD_FOLDER"],
                    filename
                )

                photo.save(save_path)

                photo_url = "/" + save_path.replace("\\", "/")

            new_message = ChatMessage(
                sender_id=user_id,
                receiver_id=partner,
                message=message,
                photo_url=photo_url,
                gift=False,
                is_read=False
            )

            db.session.add(new_message)
            current_user.coins -= 30
            db.session.commit()
            
            socketio.emit(
                "new_message",
                {
                    "sender_id": user_id,
                    "message": message,
                    "photo_url": photo_url,
                    "created_at": datetime.now().strftime("%H:%M")
                },
                room=partner
            )

        except Exception as e:
            db.session.rollback()
            print("チャット保存エラー:", str(e))
            return jsonify({
                "error": "チャット保存に失敗しました"
            }), 500

    # -------------------------
    # 履歴
    # -------------------------

    history = (
        ChatMessage.query
        .filter(
            (
                (ChatMessage.sender_id == user_id)
                &
                (ChatMessage.receiver_id == partner)
            )
            |
            (
                (ChatMessage.sender_id == partner)
                &
                (ChatMessage.receiver_id == user_id)
            )
        )
        .order_by(ChatMessage.created_at.asc())
        .all()
    )

    ChatMessage.query.filter_by(
        receiver_id=user_id,
        sender_id=partner,
        is_read=False
    ).update({"is_read": True})

    db.session.commit()

    return render_template(
        "chat_room.html",
        partner=partner,
        partner_user=partner_user,
        history=history,
        user_id=user_id
    )




# -------------------------
# チャットAPI（Flutter用）
# -------------------------
@app.route("/chat/send", methods=["POST"])
def chat_send():

    data = request.get_json(
        silent=True
    ) or {}

    user_id = data.get("id")
    partner = data.get("partner")
    message = data.get("message")

    user = db.session.get(
        User,
        user_id
    )

    partner_user = db.session.get(
        User,
        partner
    )

    if not user:
        return jsonify({
            "error": "ユーザーが存在しません"
        }), 404

    if not partner_user:
        return jsonify({
            "error": "相手が存在しません"
        }), 404

    if (user.coins or 0) < 30:
        return jsonify({
            "error": "コイン不足（30必要）"
        }), 403

    try:

        user.coins -= 30

        db.session.commit()

    except Exception as e:

        db.session.rollback()

        print(
            "チャットAPI DBエラー:",
            str(e)
        )

        return jsonify({
            "error": "コイン処理に失敗しました"
        }), 500

    now = time.time()

    chats.setdefault(
        user_id,
        []
    ).append({
        "partner": partner,
        "sender": user_id,
        "message": message,
        "photo": None,
        "is_read": False,
        "gift": False,
        "timestamp": now
    })

    chats.setdefault(
        partner,
        []
    ).append({
        "partner": user_id,
        "sender": user_id,
        "message": message,
        "photo": None,
        "is_read": False,
        "gift": False,
        "timestamp": now
    })

    save_json(
        CHATS_FILE,
        chats
    )

    return jsonify({
        "message": "送信完了",
        "coins": user.coins
    })

GIFTS = {
    "tulip": {"name": "チューリップ", "coins": 1, "star": 1},
    "bronze": {"name": "銅", "coins": 10, "star": 5},
    "silver": {"name": "銀", "coins": 30, "star": 15},
    "gold": {"name": "金", "coins": 60, "star": 30},
    "sapphire": {"name": "サファイア", "coins": 120, "star": 70},
    "emerald": {"name": "エメラルド", "coins": 200, "star": 120},
    "diamond": {"name": "ダイヤ", "coins": 500, "star": 300},
    "platinum": {"name": "プラチナ", "coins": 1000, "star": 700},
    "ice_pillar": {"name": "氷の柱", "coins": 10000, "star": 2000},
    "heart_rain": {"name": "ハートの雨", "coins": 30000, "star": 5000},
    "gem_explosion": {"name": "宝石の爆発", "coins": 50000, "star": 10000},
    "love_dragon": {"name": "恋の龍", "coins": 100000, "star": 50000}
}

COUPLE_LINK_LEVELS = {

    100: {
        "name": "LINK II",
        "unlock": "PAIR QUIZ"
    },

    500: {
        "name": "LINK III",
        "unlock": "ペア装飾"
    },

    1500: {
        "name": "LINK IV",
        "unlock": "HEART BATTLE"
    },

    5000: {
        "name": "LINK V",
        "unlock": "ペア称号"
    },

    10000: {
        "name": "ETERNAL LINK",
        "unlock": "SECRET GAME"
    }

}  


@app.route(
    "/send_gift",
    methods=["POST"]
)
def send_gift():

    data = request.get_json(
        silent=True
    ) or {}

    sender = session.get(
        "user_id"
    )

    if not sender:

        return jsonify({
            "error":
                "ログインしてください"
        }), 401


    receiver = data.get(
        "receiver"
    )

    gift_id = data.get(
        "gift_id"
    )


    # =====================================
    # 入力確認
    # =====================================

    if not receiver:

        return jsonify({
            "error":
                "送信相手が指定されていません"
        }), 400


    if gift_id not in GIFTS:

        return jsonify({
            "error":
                "ギフトが存在しません"
        }), 400


    if sender == receiver:

        return jsonify({
            "error":
                "自分にはギフトを送れません"
        }), 400


    # =====================================
    # ユーザー取得
    # =====================================

    sender_user = db.session.get(
        User,
        sender
    )

    receiver_user = db.session.get(
        User,
        receiver
    )


    if not sender_user:

        return jsonify({
            "error":
                "送信者が存在しません"
        }), 404


    if not receiver_user:

        return jsonify({
            "error":
                "相手が存在しません"
        }), 404


    # =====================================
    # ギフト
    # =====================================

    gift = GIFTS[
        gift_id
    ]

    cost = gift[
        "coins"
    ]

    stars = gift[
        "star"
    ]

    gift_name = gift[
        "name"
    ]


    # =====================================
    # コイン確認
    # =====================================

    if (
        sender_user.coins or 0
    ) < cost:

        return jsonify({
            "error":
                "コインが足りません"
        }), 403


    # =====================================
    # DB処理
    # =====================================
    
    try:

        sender_user.coins -= cost

        receiver_user.stars = (
            (receiver_user.stars or 0)
            + stars
        )

        gift_log = Gift(

            sender_id=sender,

            receiver_id=receiver,

            gift_type=gift_id,

            coins=cost

         )

        db.session.add(
            gift_log
        )


        db.session.commit()


    except Exception as e:

        db.session.rollback()

        print(
            "ギフトAPI DBエラー:",
            str(e)
        )

        return jsonify({
            "error":
                "ギフト処理に失敗しました"
        }), 500


    # =====================================
    # チャット履歴へ保存
    # =====================================

    timestamp = time.time()


    sender_message = (
        f"🎁 {gift_name}ギフトを送りました！"
        f"（+{stars}スター）"
    )


    receiver_message = (
        f"🎁 {gift_name}ギフトを受け取りました！"
        f"（+{stars}スター）"
    )


    chats.setdefault(
        sender,
        []
    ).append({

        "partner":
            receiver,

        "sender":
            sender,

        "message":
            sender_message,

        "photo":
            None,

        "is_read":
            False,

        "gift":
            True,

        "gift_id":
            gift_id,

        "timestamp":
            timestamp

    })


    chats.setdefault(
        receiver,
        []
    ).append({

        "partner":
            sender,

        "sender":
            sender,

        "message":
            receiver_message,

        "photo":
            None,

        "is_read":
            False,

        "gift":
            True,

        "gift_id":
            gift_id,

        "timestamp":
            timestamp

    })


    try:

        save_json(
            CHATS_FILE,
            chats
        )


    except Exception as e:

        print(
            "ギフトチャット保存エラー:",
            str(e)
        )


    # =====================================
    # 完了
    # =====================================

    print(
        sender,
        "->",
        receiver,
        gift_name,
        "ギフト送信"
    )


    return jsonify({

        "ok":
            True,

        "gift":
            gift_name,

        "gift_id":
            gift_id,

        "star_added":
            stars,

        "coins_left":
            sender_user.coins,

        "message":
            sender_message

    })

@socketio.on("send_rank_gift")
def handle_rank_gift(data):

    print(
        "========== GIFT EVENT =========="
    )

    print(data)


    sender = session.get(
        "user_id"
    )

    if not sender:

        emit(
            "gift_error",
            {
                "message":
                    "ログインしてください"
            }
        )

        return

    receiver = data.get(
        "partner"
    )

    rank = data.get(
        "rank"
    )

    if not receiver:

        emit(
            "gift_error",
            {
                "message":
                    "送信先がありません"
            }
        )

        return

    gift_id = rank

    if gift_id not in GIFTS:

        emit(
            "gift_error",
            {
                "message":
                    "ギフトが存在しません"
            }
        )
        return

    sender_user = db.session.get(
        User,
        sender
    )

    receiver_user = db.session.get(
        User,
        receiver
    )

    if (
        not sender_user
        or
        not receiver_user
    ):

        emit(
            "gift_error",
            {
                "message":
                    "ユーザーが見つかりません"
            }
        )

        return

    gift = GIFTS[
        gift_id
    ]

    cost = gift[
        "coins"
    ]

    stars = gift[
        "star"
    ]

    if (
        sender_user.coins or 0
    ) < cost:

        emit(
            "gift_error",
            {
                "message":
                    "コインが足りません"
            }
        )

        return

    try:

        sender_user.coins -= cost

        receiver_user.stars = (
            (receiver_user.stars or 0)
            + stars
        )

        gift_log = Gift(

            sender_id=sender,

            receiver_id=receiver,

            gift_type=gift_id,

            coins=cost

        )

        db.session.add(
            gift_log
        )

        db.session.commit()

        emit(
            "gift_sent",
            {
                "rank": rank,
                "stars": stars
            }
        )

        socketio.emit(
            "gift_received",
            {
                "rank": rank,
                "stars": stars
            },
            room=receiver
        )

        print(
            sender,
            "->",
            receiver,
            rank,
            "ギフト送信"
        )

    except Exception as e:

        db.session.rollback()

        emit(
            "gift_error",
            {
                "message":
                    "ギフト送信失敗"
            }
        )

        print(
            "GIFT ERROR:",
            str(e)
        )
# -------------------------
# チャットAPI（自動更新）
# -------------------------
@app.route("/chat_room_api/<partner>")
def chat_room_api(partner):
    user_id = session.get("user_id")
    if not user_id:
        return jsonify({"error": "ログインしてください"})

    my_history = chats.get(user_id, [])
    partner_history = chats.get(partner, [])

    history = []

    for item in my_history:
        if item.get("partner") == partner:
            history.append(item)

    for item in partner_history:
        if item.get("partner") == user_id:
            history.append(item)

    history.sort(key=lambda x: x.get("timestamp", 0))

    return jsonify({"history": history})


@app.route("/board")
def board():

    user_id = session.get("user_id")

    if not user_id:
        return redirect(url_for("top"))

    category = request.args.get(
        "category",
        "normal"
    )

    boards = (
        BoardPost.query
        .filter_by(category=category)
        .order_by(
            BoardPost.created_at.desc()
        )
        .all()
    )

    users = {}

    for b in boards:

     user = db.session.get(
        User,
        b.user_id
    )

    if user:
        users[b.user_id] = user

    return render_template(
    "board.html",
    boards=boards,
    category=category,
    users=users
)


@app.route("/board_post", methods=["GET", "POST"])
def board_post():



    user_id = session.get("user_id")



    if not user_id:
        return redirect(url_for("top"))



    if request.method == "POST":



        title = request.form.get("title", "")
        body = request.form.get("body", "")
        category = request.form.get("category", "normal")



        post = BoardPost(
            user_id=user_id,
            category=category,
            content=body
        )



        db.session.add(post)
        db.session.commit()



        return redirect(url_for("board"))



    return render_template(
        "board_post.html"
    )

with app.app_context():
    db.create_all()

# -------------------------
# コインページ
# -------------------------
@app.route("/coin_page")
def coin_page():
    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("top"))
    user = users.get(user_id)
    return render_template("coin_page.html", user=user)

@app.route(
    "/pay/starter_pack",
    methods=["POST"]
)
def pay_starter_pack():

    user_id = session.get(
        "user_id"
    )

    if not user_id:

        return jsonify({
            "error":
                "ログインしてください"
        }), 401

    user = db.session.get(
        User,
        user_id
    )

    if user.starter_pack_used:

        return jsonify({
            "error":
                "購入済みです"
        }), 400

    checkout_session = (
        stripe.checkout.Session.create(

            mode="payment",

            line_items=[
                {
                    "price_data": {
                        "currency":
                            "jpy",

                        "product_data": {
                            "name":
                                "初回限定100コイン"
                        },

                        "unit_amount":
                            500
                    },

                    "quantity": 1
                }
            ],

            metadata={
                "type":
                    "starter_pack",

                "user_id":
                    user_id
            },

            success_url=
                BASE_URL
                + "/pay/success"
                + "?session_id="
                + "{CHECKOUT_SESSION_ID}",

            cancel_url=
                BASE_URL
                + "/pay/cancel"

        )
    )

    return jsonify({
        "url":
            checkout_session.url
    })
# -------------------------
# Stripe決済
# -------------------------
@app.route("/pay/stripe", methods=["POST"])
def pay_stripe():

    user_id = session.get("user_id")

    if not user_id:
        return jsonify({
            "error": "ログインしてください"
        }), 401

    user = db.session.get(User, user_id)

    if not user:
      return jsonify({
        "error": "ユーザーが存在しません"
    }), 404

    data = request.get_json(
        silent=True
    ) or {}

    try:
        coin = int(
            data.get("amount", 0)
        )
    except (TypeError, ValueError):

        return jsonify({
            "error": "不正なコイン数です"
        }), 400


    if coin not in COIN_PRODUCTS:

        return jsonify({
            "error": "購入できないコイン数です"
        }), 400


    yen = COIN_PRODUCTS[coin]


    try:

        checkout_session = (
            stripe.checkout.Session.create(

                mode="payment",

                managed_payments={
                    "enabled": False
                },

                line_items=[
                    {
                        "price_data": {

                            "currency": "jpy",

                            "product_data": {
                                "name":
                                    f"{coin}コイン"
                            },

                            "unit_amount": yen
                        },

                        "quantity": 1
                    }
                ],

                client_reference_id=user_id,

                metadata={
                    "user_id": user_id,
                    "coins": str(coin)
                },

                success_url=(
                    BASE_URL
                    + "/pay/success"
                    + "?session_id="
                    + "{CHECKOUT_SESSION_ID}"
                ),

                cancel_url=(
                    BASE_URL
                    + "/pay/cancel"
                )
            )
        )


        return jsonify({
            "url": checkout_session.url
        })


    except stripe.error.StripeError as e:

        print(
            "Stripeエラー:",
            str(e)
        )

        return jsonify({
            "error":
                "決済ページを作成できませんでした"
        }), 500


    except Exception as e:

        print(
            "決済処理エラー:",
            str(e)
        )

        return jsonify({
            "error":
                "決済処理でエラーが発生しました"
        }), 500

def fulfill_coin_payment(checkout_session):

    # Stripe Sessionを通常のdictへ変換
    if hasattr(checkout_session, "to_dict"):
        checkout_session = checkout_session.to_dict()

    # -------------------------
    # Stripe Session ID
    # -------------------------

    session_id = checkout_session.get("id")

    if not session_id:
        raise ValueError(
            "Stripe Session ID がありません"
        )

    # -------------------------
    # 支払い状態
    # -------------------------

    payment_status = checkout_session.get(
        "payment_status"
    )

    if payment_status != "paid":
        print(
            "未決済のためコイン付与しません:",
            session_id,
            payment_status
        )
        return

    # -------------------------
    # metadata取得
    # -------------------------

    metadata = checkout_session.get(
        "metadata"
    ) or {}

    payment_type = metadata.get("type")
    user_id = metadata.get("user_id")

    if payment_type == "starter_pack":
        user = db.session.get(
            User,
            user_id
        )

        if not user:
            raise ValueError(
                f"ユーザーが存在しません: {user_id}"
            )

        if user.starter_pack_used:
            return

        user.coins = (user.coins or 0) + 100
        user.starter_pack_used = True
        db.session.commit()
        return

    coin_value = metadata.get(
        "coins"
    )

    if not user_id:
        raise ValueError(
            "metadata.user_id がありません"
        )

    if not coin_value:
        raise ValueError(
            "metadata.coins がありません"
        )

    try:
        coins = int(coin_value)
    except (TypeError, ValueError):
        raise ValueError(
            "metadata.coins が不正です"
        )

    # -------------------------
    # User取得
    # -------------------------

    user = db.session.get(
        User,
        user_id
    )

    if not user:
        raise ValueError(
            f"ユーザーが存在しません: {user_id}"
        )

    # -------------------------
    # 二重付与防止
    # -------------------------

    existing_payment = db.session.get(
        StripePayment,
        session_id
    )

    if existing_payment:
        print(
            "処理済みStripe Session:",
            session_id
        )
        return

    try:

        # コイン付与
        user.coins = (
            (user.coins or 0)
            + coins
        )

        # 決済履歴
        payment = StripePayment(
            session_id=session_id,
            user_id=user_id,
            coin=coins,
            processed=True
        )

        db.session.add(payment)

        # PostgreSQLへ確定
        db.session.commit()

        print(
            f"Stripe決済完了: "
            f"user={user_id}, "
            f"coins=+{coins}, "
            f"session={session_id}"
        )

    except Exception:
        db.session.rollback()
        raise

@app.route(
    "/stripe/webhook",
    methods=["POST"]
)
def stripe_webhook():

    payload = request.get_data()

    signature = request.headers.get(
        "Stripe-Signature"
    )

    if not STRIPE_WEBHOOK_SECRET:
        print(
            "STRIPE_WEBHOOK_SECRET が設定されていません"
        )
        return "", 500

    if not signature:
        print(
            "Stripe-Signature がありません"
        )
        return "", 400

    try:

        event = stripe.Webhook.construct_event(
            payload,
            signature,
            STRIPE_WEBHOOK_SECRET
        )

    except ValueError:

        print(
            "Webhook payloadエラー"
        )

        return "", 400

    except stripe.error.SignatureVerificationError:

        print(
            "Webhook署名エラー"
        )

        return "", 400

    try:

        if (
            event["type"]
            == "checkout.session.completed"
        ):

            checkout_session = (
                event["data"]["object"]
            )

            fulfill_coin_payment(
                checkout_session
            )

    except Exception as e:

        print(
            "Webhook処理エラー:",
            str(e)
        )

        return "", 500

    return "", 200


@app.route("/pay/cancel")
def pay_cancel():

    return redirect(
        url_for("coin_page")
    )


@app.route("/pay/success")
def pay_success():

    user_id = session.get(
        "user_id"
    )

    if not user_id:

        return redirect(
            url_for("login_page")
        )


    session_id = request.args.get(
        "session_id"
    )


    return render_template(
        "payment_success.html",
        session_id=session_id
    )


# -------------------------
# ゲーム選択ページ
# -------------------------
@app.route("/matching_page")
def matching_page():
    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("top"))
    return render_template("matching_page.html")



# -------------------------
# ゲーム1：質問で相性診断
# -------------------------

@app.route("/profile/<user_id>")
def view_profile(user_id):

    user = User.query.get_or_404(user_id)

    return render_template(
        "profile_view.html",
        user=user
    )

    rooms = {}  # スピード＆ジオゲッサー用オンライン対戦ルーム
daifugo_rooms = {}  # 大富豪用オンライン対戦ルーム
# ============================================================
# ゲーム1：PAIR LINK 相性診断
# ============================================================
# ============================================================
# PAIR LINK
# ============================================================

PAIR_LINK_ENTRY_COST = 0

PAIR_LINK_WIN_REWARD = 200

PAIR_LINK_PLAYER_COUNT = 6

PAIR_LINK_QUESTION_COUNT = 5

PAIR_REACTION_ROUNDS = 10

PAIR_REACTION_PENALTY_SECONDS = 2.0


# ============================================================
# PAIR LINK 待機ユーザー
# ============================================================

pair_link_waiting = {
    "male": [],
    "female": []
}


# ============================================================
# PAIR LINK ゲームルーム
# ============================================================

pair_link_rooms = {}


# ============================================================
# ユーザー → ゲームルーム
# ============================================================

pair_link_user_room = {}






PAIR_LINK_QUESTIONS = [

    {
        "text": "休日の理想は？",
        "options": [
            {"value": "A", "text": "家でのんびり"},
            {"value": "B", "text": "外へ遊びに行く"},
            {"value": "C", "text": "趣味に没頭"},
            {"value": "D", "text": "その日の気分"}
        ]
    },

    {
        "text": "恋人との連絡頻度は？",
        "options": [
            {"value": "A", "text": "毎日たくさん"},
            {"value": "B", "text": "1日数回"},
            {"value": "C", "text": "必要なとき"},
            {"value": "D", "text": "あまり気にしない"}
        ]
    },

    {
        "text": "理想のデートは？",
        "options": [
            {"value": "A", "text": "テーマパーク"},
            {"value": "B", "text": "カフェやレストラン"},
            {"value": "C", "text": "旅行や自然"},
            {"value": "D", "text": "家で映画やゲーム"}
        ]
    },

    {
        "text": "相手に一番求めるものは？",
        "options": [
            {"value": "A", "text": "優しさ"},
            {"value": "B", "text": "面白さ"},
            {"value": "C", "text": "誠実さ"},
            {"value": "D", "text": "一緒にいて落ち着く"}
        ]
    },

    {
        "text": "旅行するなら？",
        "options": [
            {"value": "A", "text": "温泉"},
            {"value": "B", "text": "海外"},
            {"value": "C", "text": "都会"},
            {"value": "D", "text": "自然豊かな場所"}
        ]
    },

    {
        "text": "休日に起きる時間は？",
        "options": [
            {"value": "A", "text": "朝早く"},
            {"value": "B", "text": "9時くらい"},
            {"value": "C", "text": "昼前"},
            {"value": "D", "text": "昼過ぎ"}
        ]
    },

    {
        "text": "ゲームするなら？",
        "options": [
            {"value": "A", "text": "協力ゲーム"},
            {"value": "B", "text": "対戦ゲーム"},
            {"value": "C", "text": "RPG"},
            {"value": "D", "text": "あまりゲームしない"}
        ]
    },

    {
        "text": "予定はどう決める？",
        "options": [
            {"value": "A", "text": "かなり前から"},
            {"value": "B", "text": "数日前"},
            {"value": "C", "text": "前日"},
            {"value": "D", "text": "当日のノリ"}
        ]
    },

    {
        "text": "プレゼントでもらって嬉しいものは？",
        "options": [
            {"value": "A", "text": "実用的な物"},
            {"value": "B", "text": "ファッション"},
            {"value": "C", "text": "食べ物"},
            {"value": "D", "text": "一緒にできる体験"}
        ]
    },

    {
        "text": "好きな季節は？",
        "options": [
            {"value": "A", "text": "春"},
            {"value": "B", "text": "夏"},
            {"value": "C", "text": "秋"},
            {"value": "D", "text": "冬"}
        ]
    },

    {
        "text": "デートの食事なら？",
        "options": [
            {"value": "A", "text": "おしゃれなお店"},
            {"value": "B", "text": "焼肉"},
            {"value": "C", "text": "居酒屋系"},
            {"value": "D", "text": "家で一緒に料理"}
        ]
    },

    {
        "text": "友達付き合いは？",
        "options": [
            {"value": "A", "text": "少人数で深く"},
            {"value": "B", "text": "大人数でワイワイ"},
            {"value": "C", "text": "どちらも好き"},
            {"value": "D", "text": "一人時間が多い"}
        ]
    },

    {
        "text": "会話ではどのタイプ？",
        "options": [
            {"value": "A", "text": "自分から話す"},
            {"value": "B", "text": "相手の話を聞く"},
            {"value": "C", "text": "半々"},
            {"value": "D", "text": "慣れると話す"}
        ]
    },

    {
        "text": "映画を見るなら？",
        "options": [
            {"value": "A", "text": "恋愛"},
            {"value": "B", "text": "ホラー"},
            {"value": "C", "text": "アクション"},
            {"value": "D", "text": "コメディ"}
        ]
    },

    {
        "text": "突然1万円もらったら？",
        "options": [
            {"value": "A", "text": "貯金"},
            {"value": "B", "text": "欲しい物を買う"},
            {"value": "C", "text": "美味しい物を食べる"},
            {"value": "D", "text": "遊びや旅行"}
        ]
    },

    {
        "text": "意見がぶつかったときは？",
        "options": [
            {"value": "A", "text": "すぐ話し合う"},
            {"value": "B", "text": "少し時間を置く"},
            {"value": "C", "text": "相手から話すのを待つ"},
            {"value": "D", "text": "冷静に考える"}
        ]
    },

    {
        "text": "好きなデート時間は？",
        "options": [
            {"value": "A", "text": "朝"},
            {"value": "B", "text": "昼"},
            {"value": "C", "text": "夕方"},
            {"value": "D", "text": "夜"}
        ]
    },

    {
        "text": "一番大切にしたい時間は？",
        "options": [
            {"value": "A", "text": "恋人との時間"},
            {"value": "B", "text": "友達との時間"},
            {"value": "C", "text": "趣味の時間"},
            {"value": "D", "text": "全部バランス良く"}
        ]
    },

    {
        "text": "恋人との趣味は？",
        "options": [
            {"value": "A", "text": "同じ方がいい"},
            {"value": "B", "text": "違っていてもいい"},
            {"value": "C", "text": "一部同じがいい"},
            {"value": "D", "text": "気にしない"}
        ]
    },

    {
        "text": "理想の関係は？",
        "options": [
            {"value": "A", "text": "いつも一緒"},
            {"value": "B", "text": "親友みたい"},
            {"value": "C", "text": "お互い自由"},
            {"value": "D", "text": "支え合える"}
        ]
    }

]

# ============================================================
# PAIR LINK
# 参加・6人マッチング
# ============================================================

@app.route(
    "/pair_link/join",
    methods=["POST"]
)
def pair_link_join():

    user_id = session.get(
        "user_id"
    )

    if not user_id:
        return jsonify({
            "success": False,
            "message": "ログインしてください"
        }), 401

    user = db.session.get(
        User,
        user_id
    )

    if not user:
        return jsonify({
            "success": False,
            "message": "ユーザーが存在しません"
        }), 404


    

        # ========================================================
    # コイン確認
    # この時点ではまだ引かない
    # ========================================================

    if (
        user.coins or 0
    ) < PAIR_LINK_ENTRY_COST:

        return jsonify({
            "success": False,
            "message": "参加には100 COIN必要です"
        }), 403


    # ========================================================
    # すでにゲーム参加済み
    # ========================================================

    if (
        user_id
        in pair_link_user_room
    ):

        room_id = (
            pair_link_user_room[
                user_id
            ]
        )

        return jsonify({
            "success": True,
            "matched": True,
            "room_id": room_id,
            "next_url": url_for(
                "pair_link_questions"
            )
        })


    # ========================================================
    # 性別取得
    #
    # DBに male / female が入っている想定
    # ========================================================

    gender = (
        user.gender or ""
    ).strip().lower()


    # 日本語で保存している場合にも対応
    if gender in (
        "男",
        "男性"
    ):

        gender = "male"


    elif gender in (
        "女",
        "女性"
    ):

        gender = "female"


    # ========================================================
    # 今回の3 + 3マッチング対象外
    # ========================================================

    if gender not in (
        "male",
        "female"
    ):

        return jsonify({
            "success": False,
            "message":
                "現在このゲームに参加できる設定ではありません"
        }), 400


    # ========================================================
    # 二重参加防止
    # ========================================================

    if (
        user_id
        in pair_link_waiting["male"]
        or
        user_id
        in pair_link_waiting["female"]
    ):

        return jsonify({
            "success": True,
            "waiting": True,
            "male_count": len(
                pair_link_waiting[
                    "male"
                ]
            ),
            "female_count": len(
                pair_link_waiting[
                    "female"
                ]
            )
        })


    # ========================================================
    # 待機列へ追加
    # ========================================================

    pair_link_waiting[
        gender
    ].append(
        user_id
    )


    male_count = len(
        pair_link_waiting[
            "male"
        ]
    )

    female_count = len(
        pair_link_waiting[
            "female"
        ]
    )


    print(
        "PAIR LINK WAITING:",
        male_count,
        female_count
    )


    # ========================================================
    # まだ3 + 3揃っていない
    # ========================================================

    if (
        male_count < 3
        or
        female_count < 3
    ):

        return jsonify({
            "success": True,
            "waiting": True,
            "male_count":
                male_count,
            "female_count":
                female_count,
            "total_count":
                male_count
                +
                female_count
        })


    # ========================================================
    # 3 + 3成立
    # ========================================================

    players = (

        pair_link_waiting[
            "male"
        ][:3]

        +

        pair_link_waiting[
            "female"
        ][:3]

    )


    # ========================================================
    # PostgreSQLから6人を再取得
    # ========================================================

    player_users = []


    for player_id in players:

        player = db.session.get(
            User,
            player_id
        )


        if not player:

            return jsonify({
                "success": False,
                "message":
                    "参加者情報を取得できませんでした"
            }), 409


        # ----------------------------------------------------
        # 100 COIN再確認
        # ----------------------------------------------------

        if (
            player.coins or 0
        ) < PAIR_LINK_ENTRY_COST:

            # 残高不足ユーザーを待機列から除外
            for waiting_gender in (
                "male",
                "female"
            ):

                if (
                    player_id
                    in pair_link_waiting[
                        waiting_gender
                    ]
                ):

                    pair_link_waiting[
                        waiting_gender
                    ].remove(
                        player_id
                    )


            return jsonify({
                "success": False,
                "message":
                    "参加者の残高不足によりゲームを開始できませんでした"
            }), 409


        player_users.append(
            player
        )


    # ========================================================
    # ゲームルーム作成
    # ========================================================

    room_id = str(
        uuid.uuid4()
    )


    # ========================================================
    # 20問から5問を選択
    # この6人は全員同じ5問になる
    # ========================================================

    question_indexes = (
        random.sample(
            range(
                len(
                    PAIR_LINK_QUESTIONS
                )
            ),
            PAIR_LINK_QUESTION_COUNT
        )
    )


    # ========================================================
    # 参加費
    # 6人揃ったこのタイミングで初めて徴収
    # ========================================================

    try:

        for player in player_users:

            player.coins -= (
                PAIR_LINK_ENTRY_COST
            )


        db.session.commit()


    except Exception as e:

        db.session.rollback()


        print(
            "PAIR LINK参加費エラー:",
            str(e)
        )


        return jsonify({
            "success": False,
            "message":
                "参加費の処理に失敗しました"
        }), 500


    # ========================================================
    # 待機列から6人削除
    # ========================================================

    del pair_link_waiting[
        "male"
    ][:3]


    del pair_link_waiting[
        "female"
    ][:3]


    # ========================================================
    # ゲーム情報作成
    # ========================================================

    pair_link_rooms[
        room_id
    ] = {

        "id":
            room_id,

        "players":
            players,

        "questions":
            question_indexes,

        "answers":
            {},

        "pairs":
            [],

        "reaction":
            {},

        "phase":
            "questions",

        "winner_pair":
            None,

        "results":
            [],

        "reward_paid":
            False
    }


    # ========================================================
    # ユーザーとルームを紐付け
    # ========================================================

    for player_id in players:

        pair_link_user_room[
            player_id
        ] = room_id


    # ========================================================
    # 6人へゲーム開始を通知
    # ========================================================

    for player_id in players:

        socketio.emit(

            "pair_link_game_ready",

            {

                "room_id":
                    room_id,

                "next_url":
                    url_for(
                        "pair_link_questions"
                    )

            },

            room=str(
                player_id
            )

        )


    # ========================================================
    # 最後に参加したユーザーにも結果を返す
    # ========================================================

    return jsonify({

        "success":
            True,

        "waiting":
            False,

        "matched":
            True,

        "room_id":
            room_id,

        "next_url":
            url_for(
                "pair_link_questions"
            )

    })

    

@socketio.on(
    "pair_link_join"
)
def handle_pair_link_join(
    data=None
):

    user_id = session.get(
        "user_id"
    )

    if not user_id:
        return


    print(
        "PAIR LINK SOCKET JOIN:",
        user_id,
        request.sid
    )


    join_room(
        str(
            user_id
        )
    )


    room_id = (
        pair_link_user_room.get(
            user_id
        )
    )


    if room_id:

        join_room(
            room_id
        )

        print(
            "PAIR LINK room参加:",
            user_id,
            room_id
        )

@app.route(
    "/pair_link/leave",
    methods=["POST"]
)
def pair_link_leave():

    user_id = session.get(
        "user_id"
    )

    if not user_id:
        return jsonify({
            "success": True
        })

    if user_id in pair_link_waiting["male"]:
        pair_link_waiting["male"].remove(
            user_id
        )

    if user_id in pair_link_waiting["female"]:
        pair_link_waiting["female"].remove(
            user_id
        )

    return jsonify({
        "success": True
    })




# ============================================================
# PAIR REACTION画面
# ============================================================

@app.route("/pair_reaction")
def pair_reaction():

    user_id = session.get(
        "user_id"
    )

    if not user_id:
        return redirect(
            url_for("top")
        )

    room_id = pair_link_user_room.get(
        user_id
    )

    if not room_id:
        return redirect(
            url_for("matching_question")
        )

    room = pair_link_rooms.get(
        room_id
    )

    if not room:
        return redirect(
            url_for("matching_question")
        )

    return render_template(
        "pair_reaction.html"
    )
# ============================================================
# PAIR LINK
# 質問ページ
# ============================================================

@app.route(
    "/pair_link/questions"
)
def pair_link_questions():

    user_id = session.get(
        "user_id"
    )


    if not user_id:

        return redirect(
            url_for(
                "top"
            )
        )


    # ========================================================
    # ユーザー確認
    # ========================================================

    user = db.session.get(
        User,
        user_id
    )


    if not user:

        session.pop(
            "user_id",
            None
        )

        return redirect(
            url_for(
                "top"
            )
        )


    # ========================================================
    # 所属ルーム取得
    # ========================================================

    room_id = (
        pair_link_user_room.get(
            user_id
        )
    )


    if not room_id:

        return redirect(
            url_for(
                "matching_question"
            )
        )


    room = pair_link_rooms.get(
        room_id
    )


    if not room:

        return redirect(
            url_for(
                "matching_question"
            )
        )


    # ========================================================
    # 参加者チェック
    # ========================================================

    if (
        user_id
        not in room[
            "players"
        ]
    ):

        return (
            "このゲームには参加していません",
            403
        )


    # ========================================================
    # このゲームで使う5問
    # ========================================================

    questions = [

        PAIR_LINK_QUESTIONS[
            question_index
        ]

        for question_index
        in room[
            "questions"
        ]

    ]


    # ========================================================
    # HTMLへ
    # ========================================================

    return render_template(

        "answer_page.html",

        questions=
            questions,

        room_id=
            room_id

    )


# ============================================================
# PAIR LINK
# Socket.IO参加
# ============================================================



    user_id = session.get(
        "user_id"
    )


    if not user_id:

        return


    # ========================================================
    # 個人ルーム
    # ========================================================

    join_room(
        str(
            user_id
        )
    )


    # ========================================================
    # ゲームルーム
    # ========================================================

    room_id = (
        pair_link_user_room.get(
            user_id
        )
    )


    if room_id:

        join_room(
            room_id
        )


        print(
            "PAIR LINK room参加:",
            user_id,
            room_id
        )

# ============================================================
# PAIR LINK
# 6人ボイスチャット WebRTC シグナリング
# ============================================================


@socketio.on("pair_voice_join")
def handle_pair_voice_join(data=None):

    user_id = session.get(
        "user_id"
    )

    if not user_id:
        return


    # =========================================
    # ユーザーが所属しているPAIR LINKルーム
    # =========================================

    room_id = pair_link_user_room.get(
        user_id
    )

    if not room_id:
        return


    room = pair_link_rooms.get(
        room_id
    )

    if not room:
        return


    # =========================================
    # このゲームの参加者か確認
    # =========================================

    if user_id not in room["players"]:
        return


    # =========================================
    # ボイス専用Socket.IOルーム
    # =========================================

    voice_room = (
        "pair_voice_"
        + room_id
    )


    # =========================================
    # ボイスルームへ参加
    # =========================================

    join_room(
        voice_room
    )


    print(
        "PAIR VOICE JOIN:",
        user_id,
        room_id,
        request.sid
    )


    # =========================================
    # すでに参加しているユーザーへ
    # 新規参加者を通知
    #
    # 新規参加者側からOfferを作ってもらう
    # =========================================

    socketio.emit(

        "pair_voice_peer_joined",

        {
            "peer_id":
                request.sid
        },

        room=
            voice_room,

        skip_sid=
            request.sid
    )


# ============================================================
# WebRTC Offer
# ============================================================

@socketio.on("pair_voice_offer")
def handle_pair_voice_offer(data=None):

    if not data:
        return


    user_id = session.get(
        "user_id"
    )

    if not user_id:
        return


    room_id = pair_link_user_room.get(
        user_id
    )

    if not room_id:
        return


    room = pair_link_rooms.get(
        room_id
    )

    if not room:
        return


    if user_id not in room["players"]:
        return


    target = data.get(
        "target"
    )

    sdp = data.get(
        "sdp"
    )


    if not target:
        return


    if not sdp:
        return


    print(
        "PAIR VOICE OFFER:",
        request.sid,
        "->",
        target
    )


    socketio.emit(

        "pair_voice_offer",

        {
            "from":
                request.sid,

            "sdp":
                sdp
        },

        to=
            target
    )


# ============================================================
# WebRTC Answer
# ============================================================

@socketio.on("pair_voice_answer")
def handle_pair_voice_answer(data=None):

    if not data:
        return


    user_id = session.get(
        "user_id"
    )

    if not user_id:
        return


    room_id = pair_link_user_room.get(
        user_id
    )

    if not room_id:
        return


    room = pair_link_rooms.get(
        room_id
    )

    if not room:
        return


    if user_id not in room["players"]:
        return


    target = data.get(
        "target"
    )

    sdp = data.get(
        "sdp"
    )


    if not target:
        return


    if not sdp:
        return


    print(
        "PAIR VOICE ANSWER:",
        request.sid,
        "->",
        target
    )


    socketio.emit(

        "pair_voice_answer",

        {
            "from":
                request.sid,

            "sdp":
                sdp
        },

        to=
            target
    )


# ============================================================
# WebRTC ICE Candidate
# ============================================================

@socketio.on("pair_voice_ice")
def handle_pair_voice_ice(data=None):

    if not data:
        return


    user_id = session.get(
        "user_id"
    )

    if not user_id:
        return


    room_id = pair_link_user_room.get(
        user_id
    )

    if not room_id:
        return


    room = pair_link_rooms.get(
        room_id
    )

    if not room:
        return


    if user_id not in room["players"]:
        return


    target = data.get(
        "target"
    )

    candidate = data.get(
        "candidate"
    )


    if not target:
        return


    if not candidate:
        return


    socketio.emit(

        "pair_voice_ice",

        {
            "from":
                request.sid,

            "candidate":
                candidate
        },

        to=
            target
    )


# ============================================================
# ボイスチャット退出
# ============================================================

@socketio.on("pair_voice_leave")
def handle_pair_voice_leave(data=None):

    user_id = session.get(
        "user_id"
    )

    if not user_id:
        return


    room_id = pair_link_user_room.get(
        user_id
    )

    if not room_id:
        return


    voice_room = (
        "pair_voice_"
        + room_id
    )


    print(
        "PAIR VOICE LEAVE:",
        user_id,
        room_id,
        request.sid
    )


    # =========================================
    # 他の参加者へ退出通知
    # =========================================

    socketio.emit(

        "pair_voice_peer_left",

        {
            "peer_id":
                request.sid
        },

        room=
            voice_room,

        skip_sid=
            request.sid
    )
@app.route("/matching_question")
def matching_question():

    user_id = session.get(
        "user_id"
    )

    if not user_id:
        return redirect(
            url_for("top")
        )

    current_user = db.session.get(
        User,
        user_id
    )

    if not current_user:

        session.pop(
            "user_id",
            None
        )

        return redirect(
            url_for("top")
        )

    return render_template(
        "matching_question.html",
        user=current_user
    )


# ============================================================
# 相性スコア計算
# 同じ回答1問につき20点
# ============================================================

def pair_link_compatibility_score(
    answers_a,
    answers_b
):

    score = 0

    for answer_a, answer_b in zip(
        answers_a,
        answers_b
    ):

        if answer_a == answer_b:
            score += 20

    return score


# ============================================================
# 6人から3ペアを作る
#
# 3ペアの相性スコア合計が
# 一番高くなる組み合わせを採用
# ============================================================

def create_pair_link_pairs(room):

    players = room.get(
        "players",
        []
    )

    answers = room.get(
        "answers",
        {}
    )

    if len(players) != 6:
        return []

    for player_id in players:

        if player_id not in answers:
            return []

    best_pairs = None

    best_total_score = -1


    def search_pairs(
        remaining_players,
        current_pairs,
        current_score
    ):

        nonlocal best_pairs
        nonlocal best_total_score

        # ====================================
        # 6人全員のペアが完成
        # ====================================

        if not remaining_players:

            if current_score > best_total_score:

                best_total_score = (
                    current_score
                )

                best_pairs = [

                    {
                        "players": list(
                            pair_data[
                                "players"
                            ]
                        ),

                        "score": pair_data[
                            "score"
                        ]
                    }

                    for pair_data
                    in current_pairs
                ]

            return


        # ====================================
        # 最初の1人
        # ====================================

        first_player = (
            remaining_players[0]
        )


        # ====================================
        # 残りの誰と組ませるか全部試す
        # ====================================

        for index in range(
            1,
            len(remaining_players)
        ):

            second_player = (
                remaining_players[
                    index
                ]
            )


            pair_score = (
                pair_link_compatibility_score(

                    answers[
                        first_player
                    ],

                    answers[
                        second_player
                    ]

                )
            )


            next_remaining = (
                remaining_players[
                    1:index
                ]
                +
                remaining_players[
                    index + 1:
                ]
            )


            next_pairs = (
                current_pairs
                +
                [
                    {
                        "players": (
                            first_player,
                            second_player
                        ),

                        "score":
                            pair_score
                    }
                ]
            )


            search_pairs(
                next_remaining,
                next_pairs,
                current_score + pair_score
            )


    # ========================================
    # ペア計算開始
    # ========================================

    search_pairs(
        list(players),
        [],
        0
    )


    if not best_pairs:
        return []


    # ========================================
    # pair_1 ～ pair_3 を付与
    # ========================================

    result = []


    for index, pair_data in enumerate(
        best_pairs,
        start=1
    ):

        result.append({

            "pair_id":
                f"pair_{index}",

            "players":
                pair_data[
                    "players"
                ],

            "compatibility_score":
                pair_data[
                    "score"
                ]

        })


    return result


# ============================================================
# 相性診断回答
# ============================================================

@app.route(
    "/answer_question",
    methods=["POST"]
)
def answer_question():

    # ========================================
    # ログイン確認
    # ========================================

    user_id = session.get(
        "user_id"
    )

    if not user_id:

        return redirect(
            url_for("top")
        )


    # ========================================
    # PostgreSQLユーザー確認
    # ========================================

    current_user = db.session.get(
        User,
        user_id
    )

    if not current_user:

        session.pop(
            "user_id",
            None
        )

        return redirect(
            url_for("top")
        )


    # ========================================
    # PAIR LINKルーム取得
    # ========================================

    room_id = (
        pair_link_user_room.get(
            user_id
        )
    )


    if not room_id:

        return redirect(
            url_for(
                "matching_question"
            )
        )


    room = pair_link_rooms.get(
        room_id
    )


    if not room:

        return redirect(
            url_for(
                "matching_question"
            )
        )


    # ========================================
    # 参加者チェック
    # ========================================

    players = room.get(
        "players",
        []
    )


    if user_id not in players:

        return (
            "このゲームには参加していません",
            403
        )


    # ========================================
    # 現在のゲーム状態確認
    # ========================================

    phase = room.get(
        "phase"
    )


    if phase not in (
        "questions",
        "answering"
    ):

        return (
            "現在は回答できません",
            409
        )


    # ========================================
    # Q1 ～ Q5取得
    # ========================================

    answers = []


    for question_number in range(
        1,
        PAIR_LINK_QUESTION_COUNT + 1
    ):

        answer = request.form.get(
            f"q{question_number}"
        )


        # ====================================
        # 不正な値を拒否
        # ====================================

        if answer not in (
            "A",
            "B",
            "C",
            "D"
        ):

            return (
                f"Q{question_number}の回答が正しくありません",
                400
            )


        answers.append(
            answer
        )


    # ========================================
    # 二重回答防止
    # ========================================

    if user_id in room["answers"]:

        return render_template(
            "pair_link_waiting.html"
        )


    # ========================================
    # 回答保存
    # ========================================

    room[
        "answers"
    ][
        user_id
    ] = answers


    room[
        "phase"
    ] = "answering"


    print(
    "PAIR LINK 回答:",
    user_id,
    answers
)

    print(
    "ROOM ID:",
    room_id
)

    print(
    "ROOM PLAYERS:",
    room["players"]
)

    print(
    "ANSWER USERS:",
    list(
        room["answers"].keys()
    )
)

    answer_count = len(
    room["answers"]
)


    print(
        "PAIR LINK 回答人数:",
        answer_count,
        "/",
        PAIR_LINK_PLAYER_COUNT
    )


    # ========================================
    # 6人へ回答人数通知
    # ========================================

    socketio.emit(

        "pair_link_answer_count",

        {
            "count":
                answer_count,

            "total":
                PAIR_LINK_PLAYER_COUNT
        },

        room=room_id

    )


    # ========================================
    # まだ全員回答していない
    # ========================================

    if (
        answer_count
        < PAIR_LINK_PLAYER_COUNT
    ):

        return render_template(
            "pair_link_waiting.html"
        )


    # ========================================
    # 6人全員回答完了
    # ========================================

    print(
        "PAIR LINK 全員回答完了:",
        room_id
    )


    # ========================================
    # 相性から3ペア作成
    # ========================================
    print(
    "ROOM ANSWERS:",
    room["answers"]
)
    pairs = create_pair_link_pairs(
        room
    )

    print(
    "PAIRS LENGTH:",
    len(pairs)
)
    
    if len(pairs) != 3:

        print(
            "PAIR LINK ペア作成失敗:",
            pairs
        )

        return (
            "ペア作成に失敗しました",
            500
        )


    # ========================================
    # ペア保存
    # ========================================

    room[
        "pairs"
    ] = pairs


    # ========================================
    # PAIR REACTIONデータ作成
    # ========================================

    reaction_data = {}


    for pair_data in pairs:

        pair_id = pair_data[
            "pair_id"
        ]


        reaction_data[
            pair_id
        ] = {

            "players":
                pair_data[
                    "players"
                ],

            "times":
                {},

            "total_time":
                None,

            "finished":
                False

        }


    room[
        "reaction"
    ] = reaction_data


    # ========================================
    # PAIR REACTIONフェーズへ
    # ========================================

    room[
        "phase"
    ] = "reaction"


    # ========================================
    # デバッグ表示
    # ========================================

    for pair_data in pairs:

        print(
            "PAIR LINK PAIR:",
            pair_data[
                "pair_id"
            ],
            pair_data[
                "players"
            ],
            "相性:",
            pair_data[
                "compatibility_score"
            ]
        )


    # ========================================
    # 6人全員にPAIR REACTION開始通知
    # ========================================

    socketio.emit(

        "pair_link_all_answered",

        {
            "count":
                PAIR_LINK_PLAYER_COUNT,

            "next_url":
                url_for(
                    "pair_reaction"
                )
        },

        room=room_id

    )


    # ========================================
    # 最後に回答した人も待機画面へ
    # Socket.IO通知で自動遷移
    # ========================================

    return render_template(
        "pair_link_waiting.html"
    )


# ============================================================
# 回答待機画面
# Socket.IOルーム参加
# ============================================================

@socketio.on(
    "pair_link_join_waiting"
)
def handle_pair_link_join_waiting(
    data=None
):

    user_id = session.get(
        "user_id"
    )


    if not user_id:
        return


    room_id = (
        pair_link_user_room.get(
            user_id
        )
    )


    if not room_id:
        return


    room = pair_link_rooms.get(
        room_id
    )


    if not room:
        return


    # ========================================
    # 6人共通ルームへ参加
    # ========================================

    join_room(
        room_id
    )


    # ========================================
    # 現在の回答人数
    # ========================================

    answer_count = len(
        room.get(
            "answers",
            {}
        )
    )


    # ========================================
    # 接続した本人へ人数通知
    # ========================================

    emit(

        "pair_link_answer_count",

        {
            "count":
                answer_count,

            "total":
                PAIR_LINK_PLAYER_COUNT
        }

    )


    print(
        "PAIR LINK 待機room参加:",
        user_id,
        room_id,
        answer_count
    )


    # ========================================
    # すでに6人回答済みだった場合
    #
    # 通知より後にページを開いた人も
    # PAIR REACTIONへ進める
    # ========================================

    if (
        room.get("phase")
        == "reaction"
    ):

        emit(

            "pair_link_all_answered",

            {
                "count":
                    PAIR_LINK_PLAYER_COUNT,

                "next_url":
                    url_for(
                        "pair_reaction"
                    )
            }

        )





# ==========================================
# 五目並べ
# PostgreSQL + Socket.IO版
# ==========================================

GOMOKU_ENTRY_COST = 50
GOMOKU_WIN_REWARD = 100

GOMOKU_BOARD_SIZE = 15
GOMOKU_TURN_SECONDS = 20


# ==========================================
# 空盤面
# ==========================================

def create_gomoku_board():

    return [
        [
            0
            for _ in range(GOMOKU_BOARD_SIZE)
        ]
        for _ in range(GOMOKU_BOARD_SIZE)
    ]


# ==========================================
# 五目並べホーム
# ==========================================

@app.route("/gomoku_home")
def gomoku_home():

    user_id = session.get(
        "user_id"
    )

    if not user_id:

        return redirect(
            url_for("top")
        )


    user = db.session.get(
        User,
        user_id
    )


    if not user:

        return redirect(
            url_for("top")
        )


    return render_template(
        "gomoku_home.html",
        user_id=user_id,
        coins=user.coins or 0
    )


# ==========================================
# マッチング要求
# ==========================================

@socketio.on("gomoku_match_request")
def gomoku_match_request():

    user_id = session.get(
        "user_id"
    )


    if not user_id:

        socketio.emit(
            "match_error",
            {
                "message":
                    "ログインしてください"
            }
        )

        return


    user = db.session.get(
        User,
        user_id
    )


    if not user:

        socketio.emit(
            "match_error",
            {
                "message":
                    "ユーザーが存在しません"
            }
        )

        return


    # ======================================
    # すでに対局中 / 待機中か
    # ======================================

    existing_room = db.session.execute(

        db.select(
            GomokuRoom
        )

        .where(
            GomokuRoom.status.in_(
                [
                    "waiting",
                    "playing"
                ]
            )
        )

        .where(
            db.or_(
                GomokuRoom.player1_id
                    == user_id,

                GomokuRoom.player2_id
                    == user_id
            )
        )

        .order_by(
            GomokuRoom.created_at.desc()
        )

    ).scalars().first()


    if existing_room:

        room_code = (
            existing_room.room_code
        )


        join_room(
            room_code
        )


        if (
            existing_room.status
            == "waiting"
        ):

            socketio.emit(
                "gomoku_match_update",
                {
                    "count": 1,

                    "room_id":
                        room_code,

                    "message":
                        "対戦相手を待っています"
                }
            )

        else:

            socketio.emit(
                "gomoku_match_start",
                {
                    "room_id":
                        room_code,

                    "black":
                        existing_room.black_player_id,

                    "white":
                        existing_room.white_player_id
                }
            )

        return


    # ======================================
    # コイン確認
    # ======================================

    if (
        user.coins or 0
    ) < GOMOKU_ENTRY_COST:

        socketio.emit(
            "match_error",
            {
                "message":
                    f"{GOMOKU_ENTRY_COST}コイン必要です",

                "coins":
                    user.coins or 0
            }
        )

        return


    # ======================================
    # 待機中の卓を取得
    # ======================================

    waiting_room = db.session.execute(

        db.select(
            GomokuRoom
        )

        .where(
            GomokuRoom.status
                == "waiting"
        )

        .where(
            GomokuRoom.player2_id
                .is_(None)
        )

        .where(
            GomokuRoom.player1_id
                != user_id
        )

        .order_by(
            GomokuRoom.created_at.asc()
        )

    ).scalars().first()


    try:

        # ==================================
        # 待機卓なし
        # 1人目として作成
        # ==================================

        if not waiting_room:

            room_code = (
                "gomoku_"
                + uuid.uuid4().hex[:12]
            )


            room = GomokuRoom(

                room_code=
                    room_code,

                status=
                    "waiting",

                player1_id=
                    user_id,

                player2_id=
                    None,

                black_player_id=
                    None,

                white_player_id=
                    None,

                turn=
                    "black",

                board=
                    create_gomoku_board(),

                winner_id=
                    None,

                last_move_time=
                    time.time()
            )


            db.session.add(
                room
            )


            db.session.commit()


            join_room(
                room_code
            )


            print(
                "GOMOKU WAITING:",
                user_id,
                room_code
            )


            socketio.emit(
                "gomoku_match_update",
                {
                    "count":
                        1,

                    "room_id":
                        room_code,

                    "message":
                        "対戦相手を待っています"
                }
            )


            return


        # ==================================
        # 2人目
        # ==================================

        player1 = db.session.get(
            User,
            waiting_room.player1_id
        )


        if not player1:

            waiting_room.status = (
                "finished"
            )

            waiting_room.finished_at = (
                db.func.now()
            )

            db.session.commit()


            socketio.emit(
                "match_error",
                {
                    "message":
                        "待機卓を使用できません。もう一度お試しください"
                }
            )

            return


        # ==================================
        # 1人目の残高再確認
        # ==================================

        if (
            player1.coins or 0
        ) < GOMOKU_ENTRY_COST:

            waiting_room.status = (
                "finished"
            )

            waiting_room.finished_at = (
                db.func.now()
            )

            db.session.commit()


            socketio.emit(
                "match_error",
                {
                    "message":
                        "待機卓を終了しました。もう一度マッチングしてください"
                }
            )

            return


        # ==================================
        # 黒・白決定
        # ==================================

        players = [
            player1.id,
            user.id
        ]


        random.shuffle(
            players
        )


        black_player = (
            players[0]
        )


        white_player = (
            players[1]
        )


        # ==================================
        # 参加費
        # ==================================

        player1.coins = (
            (player1.coins or 0)
            - GOMOKU_ENTRY_COST
        )


        user.coins = (
            (user.coins or 0)
            - GOMOKU_ENTRY_COST
        )


        # ==================================
        # 対局開始
        # ==================================

        waiting_room.player2_id = (
            user.id
        )


        waiting_room.black_player_id = (
            black_player
        )


        waiting_room.white_player_id = (
            white_player
        )


        waiting_room.turn = (
            "black"
        )


        waiting_room.status = (
            "playing"
        )


        waiting_room.board = (
            create_gomoku_board()
        )


        waiting_room.last_move_time = (
            time.time()
        )


        db.session.commit()


        room_code = (
            waiting_room.room_code
        )


        join_room(
            room_code
        )


        print(
            "GOMOKU MATCH:",
            player1.id,
            "VS",
            user.id
        )


        socketio.emit(
            "gomoku_match_start",
            {
                "room_id":
                    room_code,

                "black":
                    black_player,

                "white":
                    white_player
            },
            room=room_code
        )


    except Exception as e:

        db.session.rollback()


        print(
            "GOMOKU MATCH ERROR:",
            str(e)
        )


        socketio.emit(
            "match_error",
            {
                "message":
                    "マッチング処理に失敗しました"
            }
        )


# ==========================================
# 五目並べプレイ画面
# ==========================================

@app.route("/gomoku_play")
def gomoku_play():

    user_id = session.get(
        "user_id"
    )


    if not user_id:

        return redirect(
            url_for("top")
        )


    room_code = request.args.get(
        "room_id"
    )


    if not room_code:

        return "部屋が指定されていません"


    room = db.session.execute(

        db.select(
            GomokuRoom
        )

        .where(
            GomokuRoom.room_code
                == room_code
        )

    ).scalars().first()


    if not room:

        return "部屋が存在しません"


    if user_id == room.black_player_id:

        my_color = (
            "black"
        )

    elif user_id == room.white_player_id:

        my_color = (
            "white"
        )

    else:

        return "参加権限がありません"


    return render_template(
        "gomoku_play.html",

        room_id=
            room.room_code,

        my_color=
            my_color,

        user_id=
            user_id
    )


# ==========================================
# 勝利判定
# ==========================================

def check_gomoku_winner(
    board,
    x,
    y,
    stone
):

    directions = [
        (1, 0),
        (0, 1),
        (1, 1),
        (1, -1)
    ]


    for dx, dy in directions:

        count = 1


        tx = x + dx
        ty = y + dy


        while (
            0 <= tx < GOMOKU_BOARD_SIZE
            and
            0 <= ty < GOMOKU_BOARD_SIZE
            and
            board[ty][tx] == stone
        ):

            count += 1

            tx += dx
            ty += dy


        tx = x - dx
        ty = y - dy


        while (
            0 <= tx < GOMOKU_BOARD_SIZE
            and
            0 <= ty < GOMOKU_BOARD_SIZE
            and
            board[ty][tx] == stone
        ):

            count += 1

            tx -= dx
            ty -= dy


        if count >= 5:

            return True


    return False


# ==========================================
# Socket.IO room参加
# ==========================================

# ==========================================
# 五目並べ
# 対局ルーム参加
# ==========================================

@socketio.on("join_gomoku_room")
def join_gomoku_room_handler(data):

    user_id = session.get(
        "user_id"
    )

    if not user_id:

        socketio.emit(
            "gomoku_error",
            {
                "message":
                    "ログインしてください"
            }
        )

        return


    room_code = data.get(
        "room_id"
    )


    if not room_code:

        socketio.emit(
            "gomoku_error",
            {
                "message":
                    "ルームIDがありません"
            }
        )

        return


    # ======================================
    # DBから対局ルーム取得
    # ======================================

    room = db.session.execute(

        db.select(
            GomokuRoom
        )

        .where(
            GomokuRoom.room_code
            == room_code
        )

    ).scalars().first()


    if not room:

        socketio.emit(
            "gomoku_error",
            {
                "message":
                    "対局ルームが見つかりません"
            }
        )

        return


    # ======================================
    # この対局の参加者か確認
    # ======================================

    if user_id not in (
        room.player1_id,
        room.player2_id
    ):

        socketio.emit(
            "gomoku_error",
            {
                "message":
                    "この対局には参加できません"
            }
        )

        return


    # ======================================
    # Socket.IO roomへ参加
    # ======================================

    join_room(
        room_code
    )


    # ======================================
    # 自分の色を判定
    # ======================================

    if (
        user_id
        == room.black_player_id
    ):

        my_color = (
            "black"
        )

    elif (
        user_id
        == room.white_player_id
    ):

        my_color = (
            "white"
        )

    else:

        my_color = (
            None
        )


    print(
        "GOMOKU ROOM JOIN:",
        user_id,
        room_code,
        my_color
    )


    # ======================================
    # 参加した本人へ現在状態を返す
    # ======================================

    socketio.emit(
        "gomoku_update",

        {
            "board":
                room.board,

            "turn":
                room.turn,

            "my_color":
                my_color,

            "black":
                room.black_player_id,

            "white":
                room.white_player_id,

            "winner":
                room.winner_id,

            "status":
                room.status
        },

        room=request.sid
    )


# ==========================================
# 石を置く
# ==========================================

@socketio.on("gomoku_place")
def gomoku_place(data):

    user_id = session.get(
        "user_id"
    )


    if not user_id:

        return


    room_code = data.get(
        "room_id"
    )


    if not room_code:

        return


    try:

        x = int(
            data.get("x")
        )

        y = int(
            data.get("y")
        )

    except (
        TypeError,
        ValueError
    ):

        return


    # ======================================
    # 座標確認
    # ======================================

    if not (
        0 <= x < GOMOKU_BOARD_SIZE
        and
        0 <= y < GOMOKU_BOARD_SIZE
    ):

        return


    room = db.session.execute(

        db.select(
            GomokuRoom
        )

        .where(
            GomokuRoom.room_code
                == room_code
        )

    ).scalars().first()


    if not room:

        return


    if room.status != "playing":

        return


    if room.winner_id is not None:

        return


    # ======================================
    # 参加者確認
    # ======================================

    if user_id not in (
        room.black_player_id,
        room.white_player_id
    ):

        return


    # ======================================
    # 手番確認
    # ======================================

    if (
        user_id
        == room.black_player_id
        and
        room.turn == "black"
    ):

        stone = 1


    elif (
        user_id
        == room.white_player_id
        and
        room.turn == "white"
    ):

        stone = 2


    else:

        return


    # ======================================
    # 盤面コピー
    # ======================================

    board = [
        list(row)
        for row in room.board
    ]


    # ======================================
    # すでに石がある
    # ======================================

    if board[y][x] != 0:

        return


    # ======================================
    # 石を置く
    # ======================================

    board[y][x] = stone


    room.board = (
        board
    )


    room.last_move_time = (
        time.time()
    )


    # ======================================
    # 勝利判定
    # ======================================

    if check_gomoku_winner(
        board,
        x,
        y,
        stone
    ):

        winner = db.session.get(
            User,
            user_id
        )


        if not winner:

            db.session.rollback()
            return


        room.winner_id = (
            user_id
        )


        room.status = (
            "finished"
        )


        room.finished_at = (
            db.func.now()
        )


        winner.coins = (
            (winner.coins or 0)
            + GOMOKU_WIN_REWARD
        )

        winner.gomoku_wins = (
    winner.gomoku_wins or 0
) + 1

        loser_id = (
    room.white_player_id
    if user_id == room.black_player_id
    else room.black_player_id
)

    loser = db.session.get(
    User,
    loser_id
)

    if loser:

        loser.gomoku_losses = (
        loser.gomoku_losses or 0
    ) + 1

        winner.gomoku_rating = (
    winner.gomoku_rating or 1200
) + 25

    if loser:

        loser.gomoku_rating = max(
        100,
        (loser.gomoku_rating or 1200)
        - 25
    )



        try:

            db.session.commit()


        except Exception as e:

            db.session.rollback()


            print(
                "GOMOKU WIN ERROR:",
                str(e)
            )


            return


        print(
            "GOMOKU WINNER:",
            user_id
        )


        socketio.emit(
            "gomoku_update",
            {
                "board":
                    board,

                "turn":
                    room.turn
            },
            room=room_code
        )


        socketio.emit(
            "gomoku_finish",
            {
                "winner":
                    user_id,

                "reward":
                    GOMOKU_WIN_REWARD
            },
            room=room_code
        )


        return


    # ======================================
    # 次のターン
    # ======================================

    room.turn = (
        "white"
        if room.turn == "black"
        else "black"
    )


    try:

        db.session.commit()


    except Exception as e:

        db.session.rollback()


        print(
            "GOMOKU MOVE ERROR:",
            str(e)
        )


        return


    # ======================================
    # 両プレイヤーへ盤面送信
    # ======================================

    socketio.emit(
        "gomoku_update",
        {
            "board":
                board,

            "turn":
                room.turn
        },
        room=room_code
    )


# ==========================================
# 結果画面
# ==========================================

@app.route("/gomoku_result")
def gomoku_result():

    user_id = session.get(
        "user_id"
    )


    if not user_id:

        return redirect(
            url_for("top")
        )


    user = db.session.get(
        User,
        user_id
    )


    if not user:

        return redirect(
            url_for("top")
        )


    result = request.args.get(
        "result"
    )


    return render_template(
        "gomoku_result.html",

        result=
            result,

        coins=
            user.coins or 0
    )


# ==========================================
# 20秒ターン制限
# ==========================================
# ==========================================
# 五目並べ
# 20秒時間切れ監視
# ==========================================

def check_gomoku_timeout():

    while True:

        socketio.sleep(1)

        try:

            with app.app_context():

                now = time.time()

                playing_rooms = (
                    db.session.execute(

                        db.select(
                            GomokuRoom
                        )

                        .where(
                            GomokuRoom.status
                            == "playing"
                        )

                    )
                    .scalars()
                    .all()
                )


                for room in playing_rooms:

                    # すでに終了している場合
                    if room.winner_id:

                        continue


                    # 時刻がまだ設定されていない場合
                    if not room.last_move_time:

                        room.last_move_time = now

                        db.session.commit()

                        continue


                    elapsed = (
                        now
                        - room.last_move_time
                    )


                    # まだ20秒経っていない
                    if (
                        elapsed
                        <= GOMOKU_TURN_SECONDS
                    ):

                        continue


                    # ==================================
                    # 時間切れになったプレイヤー
                    # ==================================

                    if room.turn == "black":

                        loser_id = (
                            room.black_player_id
                        )

                        winner_id = (
                            room.white_player_id
                        )

                    else:

                        loser_id = (
                            room.white_player_id
                        )

                        winner_id = (
                            room.black_player_id
                        )


                    # 念のため確認
                    if (
                        not winner_id
                        or
                        not loser_id
                    ):

                        continue


                    winner = db.session.get(
                        User,
                        winner_id
                    )


                    if not winner:

                        continue


                    # ==================================
                    # 勝者へ100コイン
                    # ==================================

                    winner.coins = (
                        (winner.coins or 0)
                        + GOMOKU_WIN_REWARD
                    )

                    winner.gomoku_wins = (
    winner.gomoku_wins or 0
) + 1
                    loser = db.session.get(
                    User,
                    loser_id
)

                    if loser:

                      loser.gomoku_losses = (
                      loser.gomoku_losses or 0
    ) + 1

                      winner.gomoku_rating = (
                      winner.gomoku_rating or 1200
) + 25

                    if loser:

                      loser.gomoku_rating = max(
        100,
        (loser.gomoku_rating or 1200)
        - 25
    )


                    # ==================================
                    # 対局終了
                    # ==================================

                    room.winner_id = (
                        winner_id
                    )


                    room.status = (
                        "finished"
                    )


                    room.finished_at = (
                        db.func.now()
                    )


                    db.session.commit()


                    print(
                        "GOMOKU TIMEOUT:"
                    )

                    print(
                        "LOSER:",
                        loser_id
                    )

                    print(
                        "WINNER:",
                        winner_id
                    )


                    # ==================================
                    # 2人へ時間切れ通知
                    # ==================================

                    socketio.emit(
                        "gomoku_timeout_finish",

                        {
                            "winner":
                                winner_id,

                            "loser":
                                loser_id,

                            "reward":
                                GOMOKU_WIN_REWARD
                        },

                        room=room.room_code
                    )


                    # 通常の終了イベントも送る
                    socketio.emit(
                        "gomoku_finish",

                        {
                            "winner":
                                winner_id,

                            "reward":
                                GOMOKU_WIN_REWARD,

                            "reason":
                                "timeout"
                        },

                        room=room.room_code
                    )


        except Exception as e:

            db.session.rollback()

            print(
                "GOMOKU TIMEOUT ERROR:",
                str(e)
            )

# ==========================================
# タイムアウト監視開始
# ==========================================

gomoku_timeout_thread = threading.Thread(
    target=check_gomoku_timeout,
    daemon=True
)

gomoku_timeout_thread.start()

@app.route("/gomoku_ranking")
def gomoku_ranking():

    users = (
        User.query
        .order_by(
            User.gomoku_rating.desc()
        )
        .limit(100)
        .all()
    )

    champion = (
        GomokuSeason.query
        .order_by(
            GomokuSeason.id.desc()
        )
        .first()
    )

    from datetime import datetime

    season_end = datetime(
      2027,
      3,
      31,
      23,
      59,
      59
)

    days_left = (
     season_end
    -
    datetime.now()
).days

    return render_template(
        "gomoku_ranking.html",
        users=users,
        champion=champion,
        days_left=days_left
    )






# -------------------------
# ヘキシーブ
# -------------------------
@app.route("/hexeve_home")
def hexeve_home():

    user_id = session.get(
        "user_id"
    )

    if not user_id:

        return redirect(
            url_for("top")
        )

    user = User.query.get(
        user_id
    )

    if not user:

        return redirect(
            url_for("top")
        )

    champion = (
        User.query
        .order_by(
            User.hexeve_rating.desc()
        )
        .first()
    )

    top_players = (
        User.query
        .order_by(
            User.hexeve_rating.desc()
        )
        .limit(3)
        .all()
    )

    top1 = \
        top_players[0] \
        if len(top_players)>0 \
        else None

    top2 = \
        top_players[1] \
        if len(top_players)>1 \
        else None

    top3 = \
        top_players[2] \
        if len(top_players)>2 \
        else None

    rank = (
        User.query
        .filter(
            User.hexeve_rating >
            user.hexeve_rating
        )
        .count()
        + 1
    )

    wins = user.hexeve_wins
    losses = user.hexeve_losses

    total = wins + losses

    win_rate = (
        round(
            wins / total * 100,
            1
        )
        if total > 0
        else 0
    )

    deck = (
        HexeveDeck.query
        .filter_by(
            user_id=user_id
        )
        .first()
    )

    deck_count = (
        len(deck.card_names)
        if deck
        else 0
    )

    return render_template(
        "hexeve_home.html",
        user=user,
        champion=champion,
        rank=rank,
        win_rate=win_rate,
        top1=top1,
        top2=top2,
        top3=top3,
        deck=deck,
        deck_count=deck_count
    )

@app.route("/hexeve_cards")
def hexeve_cards():

    user_id = session.get("user_id")

    if not user_id:

        return redirect(
            url_for("top")
        )

    cards = [

        {
            "name":"ソードマン",
            "file":"swordsman.png"
        },

        {
            "name":"アーチャー",
            "file":"archer.png"
        },

        {
            "name":"ナイト",
            "file":"knight.png"
        },

        {
            "name":"アサシン",
            "file":"assassin.png"
        },

        {
            "name":"ヒーラー",
            "file":"healer.png"
        },

        {
            "name":"ゴーレム",
            "file":"golem.png"
        },

        {
            "name":"フロストランサー",
            "file":"frostLancer.png"
        },

        {
            "name":"ウィザード",
            "file":"wizard.png"
        },

        {
            "name":"ドラゴン",
            "file":"dragon.png"
        },

        {
            "name":"フェニックス",
            "file":"phoenix.png"
        },

        {
            "name":"ファイア",
            "file":"fire.png"
        },

        {
            "name":"ファイアボール",
            "file":"fireball.png"
        },

        {
            "name":"アイスランス",
            "file":"icelance.png"
        },

        {
            "name":"ライトニング",
            "file":"lightning.png"
        },

        {
            "name":"メテオ",
            "file":"meteor.png"
        },

        {
            "name":"ダークネス",
            "file":"darkness.png"
        },

        {
            "name":"ウィンドカッター",
            "file":"windcutter.png"
        },

        {
            "name":"アーマーブレイク",
            "file":"armor_break.png"
        },

{
    "name":"領土突破",
    "file":"raigekitoppa.png"
},

{
    "name":"領土奪取",
    "file":"ryoudodassyu.png"
},

{
    "name":"バリケード",
    "file":"barike-do.png"
},

{
    "name":"氷の壁",
    "file":"koorinokabe.png"
},

{
    "name":"全面制圧",
    "file":"zenhouseiatu.png"
},

{
    "name":"領土拡大",
    "file":"ryoudokakudai.png"
},

{
    "name":"エリアコントロール",
    "file":"eriakontoro-ru.png"
},

{
    "name":"時間停止",
    "file":"jikanteisi.png"
},

{
    "name":"終焉の領域",
    "file":"syuuennnoryouiki.png"
},

{
    "name":"龍王の息吹",
    "file":"ryuuounoibuki.png"
},

{
    "name":"石の設置",
    "file":"isinosetti.png"
},

{
    "name":"森の壁",
    "file":"morinokabe.png"
},

{
    "name":"炎の壁",
    "file":"honoonokabe.png"
},

{
    "name":"トラップ",
    "file":"torappu.png"
},

{
    "name":"重力の鎖",
    "file":"juuryokunokusari.png"
},

{
    "name":"大地の揺らぎ",
    "file":"daitinoyuragi.png"
}

        



        

    ]

    return render_template(
        "hexeve_cards.html",
        cards=cards
    )

@app.route("/hexeve_deck")
def hexeve_deck():

    user_id = session.get("user_id")

    if not user_id:
        return redirect(
            url_for("top")
        )

    cards = [

        {"name":"ソードマン","file":"swordsman.png"},
        {"name":"アーチャー","file":"archer.png"},
        {"name":"ナイト","file":"knight.png"},
        {"name":"アサシン","file":"assassin.png"},
        {"name":"ヒーラー","file":"healer.png"},
        {"name":"ゴーレム","file":"golem.png"},
        {"name":"フロストランサー","file":"frostLancer.png"},
        {"name":"ウィザード","file":"wizard.png"},
        {"name":"ドラゴン","file":"dragon.png"},
        {"name":"フェニックス","file":"phoenix.png"},
        {"name":"ファイア","file":"fire.png"},
        {"name":"ファイアボール","file":"fireball.png"},
        {"name":"アイスランス","file":"icelance.png"},
        {"name":"ライトニング","file":"lightning.png"},
        {"name":"メテオ","file":"meteor.png"},
        {"name":"ダークネス","file":"darkness.png"},
        {"name":"ウィンドカッター","file":"windcutter.png"},
        {"name":"アーマーブレイク","file":"armor_break.png"},
        {"name":"領土突破","file":"raigekitoppa.png"},
        {"name":"領土奪取","file":"ryoudodassyu.png"},
        {"name":"バリケード","file":"barike-do.png"},
        {"name":"氷の壁","file":"koorinokabe.png"},
        {"name":"全面制圧","file":"zenhouseiatu.png"},
        {"name":"領土拡大","file":"ryoudokakudai.png"},
        {"name":"エリアコントロール","file":"eriakontoro-ru.png"},
        {"name":"時間停止","file":"jikanteisi.png"},
        {"name":"終焉の領域","file":"syuuennnoryouiki.png"},
        {"name":"龍王の息吹","file":"ryuuounoibuki.png"},
        {"name":"石の設置","file":"isinosetti.png"},
        {"name":"森の壁","file":"morinokabe.png"},
        {"name":"炎の壁","file":"honoonokabe.png"},
        {"name":"トラップ","file":"torappu.png"},
        {"name":"重力の鎖","file":"juuryokunokusari.png"},
        {"name":"大地の揺らぎ","file":"daitinoyuragi.png"}

    ]   

    deck = (
        HexeveDeck.query
        .filter_by(
            user_id=user_id
        )
        .first()
    )

    saved_cards = []

    if deck:
        saved_cards = deck.card_names

    return render_template(
        "hexeve_deck.html",
        cards=cards,
        saved_cards=saved_cards
    )


@app.route(
    "/save_hexeve_deck",
    methods=["POST"]
)
def save_hexeve_deck():

    user_id = session.get(
        "user_id"
    )

    if not user_id:

        return jsonify({
            "success":False
        })

    data = request.get_json()

    cards = data.get(
        "cards",
        []
    )

    if len(cards) != 10:

        return jsonify({
            "success":False,
            "message":"10枚必要です"
        })

    deck = (
        HexeveDeck.query
        .filter_by(
            user_id=user_id
        )
        .first()
    )

    if not deck:

        deck = HexeveDeck(
            user_id=user_id
        )

        db.session.add(deck)

    deck.card_names = cards

    db.session.commit()

    return jsonify({
        "success":True
    })




ENTRY_COST = 50

REWARD_TABLE = {
    1: 100,
    2: 70,
    3: 25,
    4: 0
}

POINT_TABLE = {
    "大富豪": 3,
    "富豪": 2,
    "貧民": 1,
    "大貧民": 0
}

import uuid

daifugo_rooms = {}

waiting_players = []


@socketio.on("connect")
def connect():

    user_id = session.get("user_id")

    if user_id:
        join_room(user_id)

        print(f"{user_id} 接続")


@app.route("/matching_daifugo_home")
def matching_daifugo_home():

    user_id = session.get("user_id")

    if not user_id:
        return redirect(url_for("top"))

    return render_template(
        "matching_daifugo_home.html"
    )


@socketio.on("daifugo_match_request")
def daifugo_match_request():

    user_id = session.get("user_id")

    if not user_id:
        return

    if users[user_id]["coins"] < ENTRY_COST:

        socketio.emit(
            "match_error",
            {
                "message":
                f"{ENTRY_COST}コイン必要です"
            },
            room=user_id
        )

        return

    if user_id not in waiting_players:

        waiting_players.append(user_id)

    socketio.emit(
        "daifugo_match_update",
        {
            "count": len(waiting_players)
        }
    )

    check_daifugo_matching()


def check_daifugo_matching():

    global waiting_players

    if len(waiting_players) < 4:
        return

    players = waiting_players[:4]

    waiting_players = waiting_players[4:]

    room_id = str(uuid.uuid4())

    daifugo_rooms[room_id] = {
        "players": players,
        "joined_users": []
    }

    start_online_daifugo(room_id)

    # 4人だけへ通知
    for uid in players:

        socketio.emit(
            "daifugo_match_start",
            {
                "room_id": room_id
            },
            room=uid
        )


def start_online_daifugo(room_id):
    """Initialize the game state for a newly matched Daifugo room."""
    room = daifugo_rooms.get(room_id)
    if not room or len(room.get("players", [])) != 4:
        return

    deck = load_card_images()
    if len(deck) < 52:
        return

    random.shuffle(deck)
    now = time.time()
    room["game"] = {
        "hands": {
            f"p{i + 1}": deck[i * 13:(i + 1) * 13]
            for i in range(4)
        },
        "field": [],
        "round": 1,
        "turn": random.choice(["p1", "p2", "p3", "p4"]),
        "revolution": False,
        "bind_suit": None,
        "last_suit": None,
        "jback_active": False,
        "pass_count": 0,
        "last_player": None,
        "last_action": {f"p{i + 1}": now for i in range(4)},
        "finished": {f"p{i + 1}": False for i in range(4)},
        "finish_order": [],
        "state_mode": "normal",
        "state_message": "ゲーム開始"
    }

def check_cpu_match():

    time.sleep(CPU_WAIT_SECONDS)

    global waiting_players

    if len(waiting_players) == 0:
        return

    if len(waiting_players) >= 4:
        return

    players = waiting_players[:]

    while len(players) < 4:

        players.append(
            f"CPU{len(players)+1}"
        )

    waiting_players.clear()

    room_id = str(uuid.uuid4())

    daifugo_rooms[room_id] = {

        "players": players,

        "joined_users": [],

        "game": None,

        "created_at": time.time()
    }

    for uid in players:

        if uid.startswith("CPU"):
            continue

        socketio.emit(
            "daifugo_match_start",
            {
                "room_id": room_id
            },
            room=uid
        )

@socketio.on("disconnect")
def disconnect():

    user_id = session.get("user_id")

    if not user_id:
        return

    print(
        user_id,
        "切断"
    )

    for room_id, room in daifugo_rooms.items():

        if user_id in room["players"]:

            room.setdefault(
                "disconnected",
                []
            )

@socketio.on("connect")
def connect():

    user_id = session.get("user_id")

    if not user_id:
        return

    join_room(user_id)

    print(
        f"{user_id} 接続"
    )

    for room_id, room in daifugo_rooms.items():

        if user_id in room["players"]:

            join_room(room_id)

            if (
                "disconnected" in room
                and
                user_id in room["disconnected"]
            ):

                room["disconnected"].remove(
                    user_id
                )

                socketio.emit(
                    "reconnected",
                    {
                        "message":
                        "再接続しました"
                    },
                    room=user_id
                )

@app.route("/matching_daifugo_online_play")
def matching_daifugo_online_play():

    user_id = session.get("user_id")

    if not user_id:
        return redirect(url_for("top"))

    room_id = request.args.get("room_id")

    if room_id not in daifugo_rooms:
        return "部屋が存在しません"

    room = daifugo_rooms[room_id]

    my_pid = None

    for i, uid in enumerate(room["players"]):

        if uid == user_id:

            my_pid = f"p{i+1}"
            break

    if my_pid is None:
        return "参加権限がありません"

    game = room["game"]

    return render_template(
        "matching_daifugo_online_play.html",
        room_id=room_id,
        my_pid=my_pid,
        hands=game["hands"],
        field=game["field"],
        round=game["round"],
        state_message=game["state_message"]
    )


# -------------------------
# ゲーム開始（手札配布）
# -------------------------
# -------------------------
# ゲーム開始
# -------------------------

game = {
    "last_suit": None,
    "jback_active": False,
    "round": 1,
    "pass_count": 0,
    "last_player": None,
    "last_action": {},
}


def get_strength(card):

    order = {
        "3": 3,
        "4": 4,
        "5": 5,
        "6": 6,
        "7": 7,
        "8": 8,
        "9": 9,
        "10": 10,
        "J": 11,
        "Q": 12,
        "K": 13,
        "A": 14,
        "2": 15
    }

    return order[card["num"]]

def is_straight(cards):

    if len(cards) < 3:
        return False

    suits = {
        c["suit"]
        for c in cards
    }

    if len(suits) != 1:
        return False

    values = sorted(
        get_strength(c)
        for c in cards
    )

    for i in range(len(values) - 1):

        if values[i + 1] != values[i] + 1:
            return False

    return True

def can_play(game, pid, played):

    field = game["field"]

    revolution = game["revolution"]

    bind_suit = game["bind_suit"]

    if len(played) == 0:
        return False

    nums = {
        c["num"]
        for c in played
    }

    played_straight = is_straight(
        played
    )

    # 同じ数字か階段のみ
    if not played_straight:

        if len(nums) != 1:
            return False

    # 縛り
    if bind_suit:

        for c in played:

            if c["suit"] != bind_suit:
                return False

    # 場が空
    if not field:
        return True

    field_straight = is_straight(
        field
    )

    # 場が階段
    if field_straight:

        if not played_straight:
            return False

        if len(played) != len(field):
            return False

        played_power = min(
            get_strength(c)
            for c in played
        )

        field_power = min(
            get_strength(c)
            for c in field
        )

        if revolution:
            return played_power < field_power

        return played_power > field_power

    # 通常札

def next_turn_online(game, pid):

    order = [
        "p1",
        "p2",
        "p3",
        "p4"
    ]

    idx = order.index(pid)

    for _ in range(4):

        idx = (idx + 1) % 4

        next_pid = order[idx]

        if not game["finished"][next_pid]:
            return next_pid

    return pid

def skip_turn(game, pid):

    current = pid

    for _ in range(2):

        current = next_turn_online(
            game,
            current
        )

    return current

def apply_special_rules_online(
    game,
    played,
    pid
):

    num = played[0]["num"]

    # 8切り
    if num == "8":

        game["field"] = []

        game["bind_suit"] = None

        game["last_suit"] = None

        game["pass_count"] = 0

        game["state_mode"] = "eightcut"

        game["state_message"] = (
            f"{pid} が8切り"
        )

        return "eightcut"

    # Jバック
    if num == "J":

        game["revolution"] = (
            not game["revolution"]
        )

        game["jback_active"] = True

        game["state_mode"] = "jback"

        game["state_message"] = (
            f"{pid} がJバック"
        )

        return "jback"

    # 革命
    nums = {
        c["num"]
        for c in played
    }

    if len(played) == 4 and len(nums) == 1:

        game["revolution"] = (
            not game["revolution"]
        )

        game["state_mode"] = "revolution"

        game["state_message"] = (
            f"{pid} が革命"
        )

        return "revolution"

    # 5スキップ
    if num == "5":

        game["state_mode"] = "skip"

        game["state_message"] = (
            f"{pid} が5スキップ"
        )

        return "skip"

    game["state_mode"] = "normal"

    return "normal"

@socketio.on("play_card")
def play_card(data):

    room_id = data["room_id"]
    pid = data["pid"]
    selected = data["selected"]

    if room_id not in daifugo_rooms:
        return

    game = daifugo_rooms[room_id]["game"]

    if pid != game["turn"]:
        return

    if game["finished"][pid]:
        return

    hand = game["hands"][pid]

    played = []

    for i in selected:

        if i < 0:
            return

        if i >= len(hand):
            return

        played.append(hand[i])

    if not can_play(
        game,
        pid,
        played
    ):

        game["state_message"] = (
            "そのカードは出せません"
        )

        socketio.emit(
            "update_game",
            {
                "room_id": room_id,
                "game": game
            },
            room=room_id
        )

        return

    # 手札削除
    for i in sorted(
        selected,
        reverse=True
    ):
        hand.pop(i)

    game["hands"][pid] = hand

    game["field"] = played

    game["last_player"] = pid

    game["pass_count"] = 0

    # 縛り判定
    suits = {
        c["suit"]
        for c in played
    }

    if len(suits) == 1:

        current_suit = played[0]["suit"]

        if game["last_suit"] == current_suit:

            game["bind_suit"] = current_suit

        game["last_suit"] = current_suit

    else:

        game["last_suit"] = None

    game["last_action"][pid] = time.time()

    mode = apply_special_rules_online(
        game,
        played,
        pid
    )

    # 上がり
    if len(hand) == 0:

        if not game["finished"][pid]:
            game["finished"][pid] = True

            game["finish_order"].append(
                pid
            )

    # 最後の1人を自動追加
    alive = [
        p
        for p in game["finished"]
        if not game["finished"][p]
    ]

    if len(alive) == 1:

        last_pid = alive[0]

        game["finished"][last_pid] = True

        game["finish_order"].append(
            last_pid
        )

        finish_daifugo_game(
            room_id
        )

        return

    # ターン処理
    if mode == "eightcut":

        game["turn"] = pid

    elif mode == "skip":

        game["turn"] = skip_turn(
            game,
            pid
        )

    else:

        game["turn"] = next_turn_online(
            game,
            pid
        )

    socketio.emit(
        "update_game",
        {
            "room_id": room_id,
            "game": game
        },
        room=room_id
    )

@socketio.on("pass")
def pass_turn(data):

    room_id = data["room_id"]
    pid = data["pid"]

    if room_id not in daifugo_rooms:
        return

    game = daifugo_rooms[room_id]["game"]

    if pid != game["turn"]:
        return

    if game["finished"][pid]:
        return

    game["pass_count"] += 1

    alive_count = sum(
        1
        for p in game["finished"]
        if not game["finished"][p]
    )

    # 最後に出した人以外の全員がパス
    if game["pass_count"] >= alive_count - 1:

        game["field"] = []

        game["bind_suit"] = None

        game["last_suit"] = None

        game["pass_count"] = 0

        # Jバック解除
        if game["jback_active"]:

            game["revolution"] = (
                not game["revolution"]
            )

            game["jback_active"] = False

        game["turn"] = game["last_player"]

        game["state_mode"] = "normal"

        game["state_message"] = (
            "場流し"
        )

    else:

        game["turn"] = next_turn_online(
            game,
            pid
        )

        game["state_message"] = (
            f"{pid} がパス"
        )

    socketio.emit(
        "update_game",
        {
            "room_id": room_id,
            "game": game
        },
        room=room_id
    )

def finish_daifugo_game(room_id):

    if room_id not in daifugo_rooms:
        return

    room = daifugo_rooms[room_id]

    game = room["game"]

    finish_order = game["finish_order"][:]

    labels = [
        "大富豪",
        "富豪",
        "貧民",
        "大貧民"
    ]

    final_ranks = {}

    for i, pid in enumerate(finish_order):

        if i < len(labels):

            final_ranks[pid] = labels[i]

    # 報酬配布
    for i, pid in enumerate(finish_order):

        reward = REWARD_TABLE.get(
            i + 1,
            0
        )

        player_index = (
            int(pid.replace("p", "")) - 1
        )

        user_id = room["players"][
            player_index
        ]

        if user_id.startswith("CPU"):
            continue

        users[user_id]["coins"] += reward

    save_json(
        USERS_FILE,
        users
    )

    socketio.emit(
        "final_result",
        {
            "finish_order":
            finish_order,

            "final_ranks":
            final_ranks,

            "rewards":
            REWARD_TABLE
        },
        room=room_id
    )

    if room_id in daifugo_rooms:

        del daifugo_rooms[room_id]
# -------------------------
# ラウンド終了（全員上がった）
# -------------------------
# -------------------------
# 次ラウンド
# -------------------------
@socketio.on("next_round")
def next_round(data):

    room_id = data["room_id"]

    if room_id not in daifugo_rooms:
        return

    game = daifugo_rooms[room_id]["game"]

    # 3ラウンド終了
    if game["round"] >= 3:

        finish_daifugo_game(room_id)

        return

    labels = [
        "大富豪",
        "富豪",
        "貧民",
        "大貧民"
    ]

    ranks = {}

    for i, pid in enumerate(game["finish_order"]):

        ranks[pid] = labels[i]

    # -------------------------
    # カード交換
    # -------------------------

    def give_cards(from_pid, to_pid, count):

        hand_from = game["hands"][from_pid]

        hand_to = game["hands"][to_pid]

        sorted_from = sorted(
            hand_from,
            key=lambda c: c["value"]
        )

        give = sorted_from[:count]

        for c in give:

            hand_from.remove(c)

            hand_to.append(c)

    daifugo_pid = None
    daihinmin_pid = None

    fugo_pid = None
    hinmin_pid = None

    for pid, rank in ranks.items():

        if rank == "大富豪":
            daifugo_pid = pid

        elif rank == "大貧民":
            daihinmin_pid = pid

        elif rank == "富豪":
            fugo_pid = pid

        elif rank == "貧民":
            hinmin_pid = pid

    if daifugo_pid and daihinmin_pid:

        give_cards(
            daihinmin_pid,
            daifugo_pid,
            2
        )

    if fugo_pid and hinmin_pid:

        give_cards(
            hinmin_pid,
            fugo_pid,
            1
        )

    # -------------------------
    # ラウンド初期化
    # -------------------------

    game["field"] = []

    game["bind_suit"] = None

    game["revolution"] = False

    game["state_mode"] = "normal"

    game["state_message"] = (
        "ラウンド開始"
    )

    game["finished"] = {
        "p1": False,
        "p2": False,
        "p3": False,
        "p4": False
    }

    game["finish_order"] = []

    game["round"] += 1

    game["turn"] = random.choice(
    ["p1", "p2", "p3", "p4"]
)

    socketio.emit(
        "update_game",
        {
            "room_id": room_id,
            "game": game
        },
        room=room_id
    )

def check_afk(room_id):

    if room_id not in daifugo_rooms:
        return

    game = daifugo_rooms[room_id]["game"]

    now = time.time()

    for pid, last in game["last_action"].items():

        if now - last > 60:

            game["turn"] = next_turn_online(
                pid
            )

            socketio.emit(
                "update_game",
                {
                    "room_id": room_id,
                    "game": game
                },
                room=room_id
            )
# -------------------------
# 最終結果
# -------------------------
def finish_daifugo_game(room_id):

    if room_id not in daifugo_rooms:
        return

    room = daifugo_rooms[room_id]

    game = room["game"]

    finish_order = game["finish_order"]

    labels = [
        "大富豪",
        "富豪",
        "貧民",
        "大貧民"
    ]

    final_ranks = {}



    # -------------------------
    # 順位決定
    # -------------------------

    for i, pid in enumerate(finish_order):

        final_ranks[pid] = labels[i]

    # -------------------------
    # コイン配布
    # -------------------------

    for i, pid in enumerate(finish_order):

        reward = REWARD_TABLE.get(
            i + 1,
            0
        )

        player_index = (
            int(pid.replace("p", "")) - 1
        )

        user_id = room["players"][
            player_index
        ]

        # CPUは除外
        if user_id.startswith("CPU"):
            continue

        users[user_id]["coins"] += reward

    save_json(
        USERS_FILE,
        users
    )

    # -------------------------
    # 結果送信
    # -------------------------

    socketio.emit(
        "final_result",
        {
            "finish_order":
            finish_order,

            "final_ranks":
            final_ranks,

            "rewards":
            REWARD_TABLE
        },
        room=room_id
    )

    # -------------------------
    # 部屋削除
    # -------------------------

    if room_id in daifugo_rooms:

        del daifugo_rooms[room_id]
# -------------------------
# ゲーム3：スピードゲーム（オンライン対戦）
# -------------------------
# =========================
# スピードゲーム
# PostgreSQL + 複数卓対応
# =========================

SPEED_ENTRY_COST = 30
SPEED_WIN_REWARD = 40
SPEED_LOSE_REWARD = 20


@app.route("/speed_online")
def speed_online():

    user_id = session.get("user_id")

    if not user_id:
        return redirect(
            url_for("top")
        )

    user = db.session.get(
        User,
        user_id
    )

    if not user:
        session.pop("user_id", None)

        return redirect(
            url_for("top")
        )

    # ここではまだ参加費を引かない
    return render_template(
        "speed_online.html",
        user_id=user_id,
        coins=user.coins or 0
    )

@app.route("/speed_lobby")
def speed_lobby():

    if not session.get(
        "user_id"
    ):
        return redirect(
            url_for("top")
        )

    return render_template(
        "speed_lobby.html"
    )
# =========================
# マッチング開始
# =========================

@socketio.on("join_speed")
def on_join_speed(data):

    try:db.session.remove()

    except:pass

    print("================ SPEED JOIN ================")

    user_id = session.get("user_id")

    print("SPEED user_id:", user_id)

    if not user_id:
        socketio.emit(
            "speed_error",
            {
                "message":
                    "ログインしてください"
            }
        )
        return

    user = db.session.get(
        User,
        user_id
    )

    if not user:
        socketio.emit(
            "speed_error",
            {
                "message":
                    "ユーザーが存在しません"
            }
        )
        return

    # -------------------------
    # すでに参加中か確認
    # -------------------------

    existing_room = db.session.execute(
        db.select(SpeedRoom)
        .where(
            SpeedRoom.status.in_([
                "waiting",
                "playing"
            ])
        )
        .where(
            db.or_(
                SpeedRoom.player1_id == user_id,
                SpeedRoom.player2_id == user_id
            )
        )
    ).scalars().first()

    print(
        "SPEED existing_room:",
        existing_room.room_code
        if existing_room
        else None,
        "status:",
        existing_room.status
        if existing_room
        else None
    )
    if existing_room:

        

        room_code = (
            existing_room.room_code
        )

        join_room(room_code)

        socketio.emit(
            "speed_joined",
            {
                "room": room_code,
                "status":
                    existing_room.status
            }
        )

        return


    # -------------------------
    # コイン確認
    # -------------------------

    if (
        user.coins or 0
    ) < SPEED_ENTRY_COST:

        socketio.emit(
            "speed_error",
            {
                "message":
                    "参加には30コイン必要です",
                "coins":
                    user.coins or 0
            }
        )

        return


    # -------------------------
    # 待機中の卓を探す
    # -------------------------

    waiting_room = db.session.execute(
        db.select(SpeedRoom)
        .where(
            SpeedRoom.status
            == "waiting"
        )
        .where(
            SpeedRoom.player2_id
            .is_(None)
        )
        .order_by(
            SpeedRoom.created_at.asc()
        )
    ).scalars().first()


    try:

        # =========================
        # 待機卓がない
        # → 新しい卓を作成
        # =========================

        if not waiting_room:

            user.coins -= SPEED_ENTRY_COST

            room_code = (
                "speed_"
                + uuid.uuid4().hex[:12]
            )

            new_room = SpeedRoom(
                room_code=room_code,
                status="waiting",
                player1_id=user_id,
                player2_id=None
            )

            db.session.add(
                new_room
            )

            db.session.commit()

            join_room(
                room_code
            )

            socketio.emit(
                "speed_waiting",
                {
                    "room":
                        room_code,

                    "message":
                        "対戦相手を待っています",

                    "coins":
                        user.coins
                }
            )

            return


        # =========================
        # 待機卓がある
        # → 2人目として参加
        # =========================

        user.coins -= SPEED_ENTRY_COST

        waiting_room.player2_id = (
            user_id
        )

        waiting_room.status = (
            "playing"
        )

        delay = random.uniform(
            2,
            5
        )

        waiting_room.go_time = (
            time.time()
            + delay
        )

        db.session.commit()

        room_code = (
            waiting_room.room_code
        )

        join_room(
            room_code
        )

        # 2人とも同じ卓へ通知
        socketio.emit(
            "speed_ready",
            {
                "room":
                    room_code,

                "delay":
                    delay,

                "player1":
                    waiting_room.player1_id,

                "player2":
                    waiting_room.player2_id
            },
            room=room_code
        )


    except Exception as e:

        db.session.rollback()

        print(
            "Speedマッチングエラー:",
            str(e)
        )

        socketio.emit(
            "speed_error",
            {
                "message":
                    "マッチング処理に失敗しました"
            }
        )
  

@socketio.on("speed_reaction")
def on_speed_reaction(data):

    user_id = session.get(
        "user_id"
    )

    if not user_id:
        return

    room_code = data.get(
        "room"
    )

    try:
        reaction_time = float(
            data.get("reaction")
        )
    except (TypeError, ValueError):

        socketio.emit(
            "speed_error",
            {
                "message":
                    "リアクションタイムが不正です"
            }
        )

        return


    # -------------------------
    # 卓取得
    # -------------------------

    speed_room = db.session.execute(
        db.select(SpeedRoom)
        .where(
            SpeedRoom.room_code
            == room_code
        )
    ).scalars().first()


    if not speed_room:

        socketio.emit(
            "speed_error",
            {
                "message":
                    "対戦卓が見つかりません"
            }
        )

        return


    if speed_room.status != "playing":
        return


    # -------------------------
    # この卓の参加者か
    # -------------------------

    if user_id not in (
        speed_room.player1_id,
        speed_room.player2_id
    ):

        return


    # -------------------------
    # 二重送信確認
    # -------------------------

    old_result = db.session.execute(
        db.select(SpeedResult)
        .where(
            SpeedResult.room_id
            == speed_room.id
        )
        .where(
            SpeedResult.user_id
            == user_id
        )
    ).scalars().first()


    if old_result:
        return


    try:

        result = SpeedResult(
            room_id=speed_room.id,
            user_id=user_id,
            reaction_time=reaction_time
        )

        db.session.add(
            result
        )

        db.session.commit()


        # -------------------------
        # 両者の結果取得
        # -------------------------

        results = db.session.execute(
            db.select(SpeedResult)
            .where(
                SpeedResult.room_id
                == speed_room.id
            )
            .order_by(
                SpeedResult.reaction_time.asc()
            )
        ).scalars().all()


        # まだ1人
        if len(results) < 2:

            socketio.emit(
                "speed_opponent_wait",
                {
                    "message":
                        "相手の入力を待っています"
                }
            )

            return


        # -------------------------
        # 勝敗決定
        # -------------------------

        winner_result = results[0]
        loser_result = results[1]

        winner = db.session.get(
            User,
            winner_result.user_id
        )

        loser = db.session.get(
            User,
            loser_result.user_id
        )


        if not winner or not loser:
            raise ValueError(
                "対戦ユーザーが見つかりません"
            )


        # -------------------------
        # 賞金付与
        # -------------------------

        winner.coins = (
            (winner.coins or 0)
            + SPEED_WIN_REWARD
        )

        loser.coins = (
            (loser.coins or 0)
            + SPEED_LOSE_REWARD
        )

        speed_room.status = (
            "finished"
        )

        speed_room.finished_at = (
            db.func.now()
        )

        db.session.commit()


        # -------------------------
        # 両者へ結果送信
        # -------------------------

        socketio.emit(
            "speed_result",
            {
                "winner":
                    winner.id,

                "loser":
                    loser.id,

                "winner_reaction":
                    winner_result.reaction_time,

                "loser_reaction":
                    loser_result.reaction_time,

                "winner_reward":
                    SPEED_WIN_REWARD,

                "loser_reward":
                    SPEED_LOSE_REWARD
            },
            room=room_code
        )


    except Exception as e:

        db.session.rollback()

        print(
            "Speedゲーム結果エラー:",
            str(e)
        )

        socketio.emit(
            "speed_error",
            {
                "message":
                    "対戦結果の処理に失敗しました"
            }
        )
        
# -------------------------
# ゲーム4：ジオゲッサー（オンライン対戦・参加費200）
# -------------------------
GEO_ENTRY_COST = 200
GEO_WIN_REWARD = 400


@app.route("/geoguess_online")
def geoguess_online():

    user_id = session.get("user_id")

    if not user_id:
        return redirect(
            url_for("top")
        )

    user = db.session.get(
        User,
        user_id
    )

    if not user:
        session.pop("user_id", None)

        return redirect(
            url_for("top")
        )

    return render_template(
        "geoguess_online.html",
        user_id=user_id,
        coins=user.coins or 0
    )

LOCATIONS = [
    {
        "name": "鉄人28号",

        "lat": 34.656028,
        "lng": 135.144361,

        "images": [
            "/static/where/001_a.jpg.png",
            "/static/where/001_b.jpg.png",
            "/static/where/001_c.jpg.png",
            "/static/where/001_d.jpg.png"
        ]
    }
]

@socketio.on("geoguess_join")
def geoguess_join(data):

    user_id = session.get("user_id")

    if not user_id:
        socketio.emit(
            "match_error",
            {
                "message":
                    "ログインしてください"
            }
        )
        return

    user = db.session.get(
        User,
        user_id
    )

    if not user:
        socketio.emit(
            "match_error",
            {
                "message":
                    "ユーザーが存在しません"
            }
        )
        return


    # =========================
    # すでに参加中の卓
    # =========================

    existing_room = db.session.execute(
        db.select(GeoRoom)
        .where(
            GeoRoom.status.in_([
                "waiting",
                "playing"
            ])
        )
        .where(
            db.or_(
                GeoRoom.player1_id
                == user_id,

                GeoRoom.player2_id
                == user_id
            )
        )
    ).scalars().first()


    if existing_room:

        join_room(
            existing_room.room_code
        )

        socketio.emit(
            "geoguess_joined",
            {
                "room":
                    existing_room.room_code,

                "status":
                    existing_room.status
            }
        )

        return


    # =========================
    # コイン確認
    # =========================

    if (
        user.coins or 0
    ) < GEO_ENTRY_COST:

        socketio.emit(
            "match_error",
            {
                "message":
                    "参加費200コインが必要です",

                "coins":
                    user.coins or 0
            }
        )

        return


    try:

        # =========================
        # 待機卓を探す
        # =========================

        waiting_room = db.session.execute(
            db.select(GeoRoom)
            .where(
                GeoRoom.status
                == "waiting"
            )
            .where(
                GeoRoom.player2_id
                .is_(None)
            )
            .order_by(
                GeoRoom.created_at.asc()
            )
            .with_for_update(
                skip_locked=True
            )
        ).scalars().first()


        # =========================
        # 待機卓なし
        # =========================

        if not waiting_room:

            location_index = (
                random.randrange(
                    len(LOCATIONS)
                )
            )

            room_code = (
                "geo_"
                + uuid.uuid4().hex[:12]
            )

            new_room = GeoRoom(
                room_code=room_code,
                status="waiting",
                player1_id=user_id,
                player2_id=None,
                location_index=
                    location_index
            )

            db.session.add(
                new_room
            )

            db.session.commit()

            join_room(
                room_code
            )

            socketio.emit(
                "geoguess_waiting",
                {
                    "room":
                        room_code,

                    "message":
                        "対戦相手を待っています",

                    "coins":
                        user.coins or 0
                }
            )

            return


        # =========================
        # 2人目として参加
        # =========================

        player1 = db.session.execute(
            db.select(User)
            .where(
                User.id
                == waiting_room.player1_id
            )
            .with_for_update()
        ).scalar_one_or_none()

        player2 = db.session.execute(
            db.select(User)
            .where(
                User.id == user_id
            )
            .with_for_update()
        ).scalar_one_or_none()


        if not player1 or not player2:
            raise ValueError(
                "対戦ユーザーが見つかりません"
            )


        # =========================
        # 両者のコイン確認
        # =========================

        if (
            player1.coins or 0
        ) < GEO_ENTRY_COST:

            waiting_room.status = (
                "cancelled"
            )

            db.session.commit()

            socketio.emit(
                "match_error",
                {
                    "message":
                        "対戦相手のコインが不足しています"
                },
                room=waiting_room.room_code
            )

            return


        if (
            player2.coins or 0
        ) < GEO_ENTRY_COST:

            socketio.emit(
                "match_error",
                {
                    "message":
                        "参加費200コインが必要です"
                }
            )

            db.session.rollback()

            return


        # =========================
        # 参加費
        # =========================

        player1.coins -= (
            GEO_ENTRY_COST
        )

        player2.coins -= (
            GEO_ENTRY_COST
        )


        # =========================
        # 試合開始
        # =========================

        waiting_room.player2_id = (
            user_id
        )

        waiting_room.status = (
            "playing"
        )

        db.session.commit()


        room_code = (
            waiting_room.room_code
        )

        join_room(
            room_code
        )

        place = LOCATIONS[
            waiting_room.location_index
        ]


        socketio.emit(
            "geoguess_start",
            {
                "room":
                    room_code,

                "images":
                    place["images"],

                "player1":
                    waiting_room.player1_id,

                "player2":
                    waiting_room.player2_id
            },
            room=room_code
        )


    except Exception as e:

        db.session.rollback()

        print(
            "GeoGuessマッチングエラー:",
            str(e)
        )

        socketio.emit(
            "match_error",
            {
                "message":
                    "マッチングに失敗しました"
            }
        )



@socketio.on("geoguess_answer")
def geoguess_answer(data):

    user_id = session.get(
        "user_id"
    )

    if not user_id:
        return

    room_code = data.get(
        "room"
    )

    try:

        guess_lat = float(
            data.get("lat")
        )

        guess_lng = float(
            data.get("lng")
        )

    except (TypeError, ValueError):

        socketio.emit(
            "match_error",
            {
                "message":
                    "回答地点が正しくありません"
            }
        )

        return


    # =========================
    # 卓取得
    # =========================

    geo_room = db.session.execute(
        db.select(GeoRoom)
        .where(
            GeoRoom.room_code
            == room_code
        )
    ).scalars().first()


    if not geo_room:

        socketio.emit(
            "match_error",
            {
                "message":
                    "対戦卓が見つかりません"
            }
        )

        return


    if geo_room.status != "playing":
        return


    # =========================
    # この卓の参加者か確認
    # =========================

    if user_id not in (
        geo_room.player1_id,
        geo_room.player2_id
    ):
        return


    # =========================
    # 二重回答防止
    # =========================

    existing_answer = (
        db.session.execute(
            db.select(GeoAnswer)
            .where(
                GeoAnswer.room_id
                == geo_room.id
            )
            .where(
                GeoAnswer.user_id
                == user_id
            )
        )
        .scalars()
        .first()
    )


    if existing_answer:

        socketio.emit(
            "match_error",
            {
                "message":
                    "すでに回答しています"
            }
        )

        return


    try:

        answer = GeoAnswer(
            room_id=geo_room.id,
            user_id=user_id,
            guess_lat=guess_lat,
            guess_lng=guess_lng
        )

        db.session.add(
            answer
        )

        db.session.commit()


        # =========================
        # 2人の回答確認
        # =========================

        answers = db.session.execute(
            db.select(GeoAnswer)
            .where(
                GeoAnswer.room_id
                == geo_room.id
            )
            .order_by(
                GeoAnswer.created_at.asc()
            )
        ).scalars().all()


        if len(answers) < 2:

            socketio.emit(
                "geoguess_wait_answer",
                {
                    "message":
                        "相手の回答を待っています"
                }
            )

            return


        # =========================
        # 正解地点
        # =========================

        place = LOCATIONS[
            geo_room.location_index
        ]

        true_lat = float(
            place["lat"]
        )

        true_lng = float(
            place["lng"]
        )


        # =========================
        # 距離計算
        # Haversine
        # =========================

        def distance_km(
            lat1,
            lon1,
            lat2,
            lon2
        ):

            from math import (
                radians,
                sin,
                cos,
                sqrt,
                atan2
            )

            earth_radius = 6371.0

            dlat = radians(
                lat2 - lat1
            )

            dlon = radians(
                lon2 - lon1
            )

            a = (
                sin(dlat / 2) ** 2
                +
                cos(radians(lat1))
                * cos(radians(lat2))
                * sin(dlon / 2) ** 2
            )

            c = 2 * atan2(
                sqrt(a),
                sqrt(1 - a)
            )

            return (
                earth_radius * c
            )


        answer_a = answers[0]
        answer_b = answers[1]


        dist_a = distance_km(
            answer_a.guess_lat,
            answer_a.guess_lng,
            true_lat,
            true_lng
        )

        dist_b = distance_km(
            answer_b.guess_lat,
            answer_b.guess_lng,
            true_lat,
            true_lng
        )


        # =========================
        # 勝者
        # =========================

        if dist_a <= dist_b:

            winner_id = (
                answer_a.user_id
            )

            loser_id = (
                answer_b.user_id
            )

        else:

            winner_id = (
                answer_b.user_id
            )

            loser_id = (
                answer_a.user_id
            )


        winner = db.session.execute(
            db.select(User)
            .where(
                User.id == winner_id
            )
            .with_for_update()
        ).scalar_one_or_none()


        if not winner:
            raise ValueError(
                "勝者ユーザーが存在しません"
            )


        # =========================
        # 400コイン
        # =========================

        winner.coins = (
            (winner.coins or 0)
            + GEO_WIN_REWARD
        )

        geo_room.status = (
            "finished"
        )

        geo_room.finished_at = (
            db.func.now()
        )

        db.session.commit()


        # =========================
        # 結果送信
        # =========================

        socketio.emit(
            "geoguess_result",
            {
                "winner":
                    winner_id,

                "loser":
                    loser_id,

                "true_lat":
                    true_lat,

                "true_lng":
                    true_lng,

                "location_name":
                    place["name"],

                "a_user":
                    answer_a.user_id,

                "a_lat":
                    answer_a.guess_lat,

                "a_lng":
                    answer_a.guess_lng,

                "a_distance":
                    round(dist_a, 2),

                "b_user":
                    answer_b.user_id,

                "b_lat":
                    answer_b.guess_lat,

                "b_lng":
                    answer_b.guess_lng,

                "b_distance":
                    round(dist_b, 2),

                "reward":
                    GEO_WIN_REWARD
            },
            room=room_code
        )


    except Exception as e:

        db.session.rollback()

        print(
            "GeoGuess回答処理エラー:",
            str(e)
        )

        socketio.emit(
            "match_error",
            {
                "message":
                    "回答処理に失敗しました"
            }
        )


if __name__ == "__main__":
    socketio.run(app, debug=True)