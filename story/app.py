"""故事接龙游戏 - Flask + SocketIO 服务端。"""

from flask import Flask, render_template, request
from flask_socketio import SocketIO, emit, join_room, leave_room

from game import GameManager, Phase

app = Flask(__name__)
app.config["SECRET_KEY"] = "story-game-secret"
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")
manager = GameManager()


def broadcast_room(room):
    socketio.emit("game_state", room.to_public_state(), room=room.code)


@app.route("/")
def index():
    return render_template("index.html", join_code="")


@app.route("/join/<code>")
def join_link(code):
    return render_template("index.html", join_code=code.upper())


@socketio.on("connect")
def on_connect():
    emit("connected", {"sid": request.sid})

    room = manager.get_room_by_player(request.sid)
    if not room:
        return

    room.mark_online(request.sid)
    join_room(room.code)
    is_host = room.is_host(request.sid)
    emit("room_joined", {"code": room.code, "is_host": is_host, "rejoined": True})
    emit("game_state", room.to_public_state())
    name = room.get_player_name(request.sid)
    if name:
        socketio.emit("player_online", {"name": name}, room=room.code)
    broadcast_room(room)


@socketio.on("create_room")
def on_create_room(data):
    name = (data.get("name") or "").strip()
    max_players = int(data.get("max_players", 4))
    word_pack = (data.get("word_pack") or "classic").strip().lower()
    if not name:
        emit("error", {"message": "请输入昵称"})
        return
    if max_players < 2 or max_players > 8:
        emit("error", {"message": "人数需在 2-8 之间"})
        return
    if word_pack not in ("classic", "wild"):
        emit("error", {"message": "无效的词库类型"})
        return

    room = manager.create_room(request.sid, name, max_players, word_pack)
    join_room(room.code)
    emit("room_joined", {"code": room.code, "is_host": True})
    broadcast_room(room)


@socketio.on("join_room")
def on_join_room(data):
    name = (data.get("name") or "").strip()
    code = (data.get("code") or "").strip().upper()
    if not name:
        emit("error", {"message": "请输入昵称"})
        return
    if not code:
        emit("error", {"message": "请输入房间号"})
        return

    room, err, rejoined = manager.join_room(request.sid, name, code)
    if err:
        emit("error", {"message": err})
        return

    join_room(room.code)
    emit("room_joined", {"code": room.code, "is_host": room.is_host(request.sid), "rejoined": rejoined})
    broadcast_room(room)


@socketio.on("start_game")
def on_start_game():
    room = manager.get_room_by_player(request.sid)
    if not room:
        emit("error", {"message": "你不在任何房间中"})
        return
    if not room.is_host(request.sid):
        emit("error", {"message": "只有房主可以开始游戏"})
        return
    if not room.all_ready():
        emit("error", {"message": f"还需 {room.max_players - len(room.players)} 位玩家加入"})
        return

    room.start_setup()
    broadcast_room(room)


@socketio.on("set_protagonist")
def on_set_protagonist(data):
    room = manager.get_room_by_player(request.sid)
    if not room or room.phase != Phase.SETUP:
        emit("error", {"message": "当前无法设定主角"})
        return
    if request.sid != room.setup_player_id:
        emit("error", {"message": "还没轮到你设定主角"})
        return

    name = (data.get("name") or "").strip()
    try:
        age = int(data.get("age"))
    except (TypeError, ValueError):
        emit("error", {"message": "请输入有效年龄"})
        return

    err = room.set_protagonist(name, age, data.get("notes", ""))
    if err:
        emit("error", {"message": err})
        return

    broadcast_room(room)


@socketio.on("save_character_card")
def on_save_character_card(data):
    room = manager.get_room_by_player(request.sid)
    if not room:
        emit("error", {"message": "你不在任何房间中"})
        return

    card_id = (data.get("card_id") or "").strip() or None
    name = data.get("name") or ""
    notes = data.get("notes") or ""
    age_raw = data.get("age")
    age = None
    if age_raw is not None and str(age_raw).strip() != "":
        try:
            age = int(age_raw)
        except (TypeError, ValueError):
            emit("error", {"message": "请输入有效年龄"})
            return

    err = room.save_character_card(request.sid, card_id, name, age, notes)
    if err:
        emit("error", {"message": err})
        return

    broadcast_room(room)


@socketio.on("send_chat")
def on_send_chat(data):
    room = manager.get_room_by_player(request.sid)
    if not room:
        emit("error", {"message": "你不在任何房间中"})
        return

    err = room.add_chat_message(request.sid, data.get("message", ""))
    if err:
        emit("error", {"message": err})
        return

    broadcast_room(room)


@socketio.on("end_round_early")
def on_end_round_early():
    room = manager.get_room_by_player(request.sid)
    if not room:
        emit("error", {"message": "你不在任何房间中"})
        return
    if not room.is_host(request.sid):
        emit("error", {"message": "只有房主可以提前结束回合"})
        return

    err = room.end_round_early()
    if err:
        emit("error", {"message": err})
        return

    broadcast_room(room)


@socketio.on("extend_round")
def on_extend_round():
    room = manager.get_room_by_player(request.sid)
    if not room:
        emit("error", {"message": "你不在任何房间中"})
        return
    if not room.is_host(request.sid):
        emit("error", {"message": "只有房主可以延长回合"})
        return

    err = room.extend_round()
    if err:
        emit("error", {"message": err})
        return

    broadcast_room(room)


@socketio.on("reroll_word")
def on_reroll_word():
    room = manager.get_room_by_player(request.sid)
    if not room:
        emit("error", {"message": "你不在任何房间中"})
        return

    err = room.reroll_word(request.sid)
    if err:
        emit("error", {"message": err})
        return

    broadcast_room(room)


@socketio.on("select_word")
def on_select_word(data):
    room = manager.get_room_by_player(request.sid)
    if not room:
        emit("error", {"message": "你不在任何房间中"})
        return

    word = (data.get("word") or "").strip()
    err = room.select_word(request.sid, word)
    if err:
        emit("error", {"message": err})
        return

    broadcast_room(room)


@socketio.on("submit_sentence")
def on_submit_sentence(data):
    room = manager.get_room_by_player(request.sid)
    if not room:
        emit("error", {"message": "你不在任何房间中"})
        return

    sentence = data.get("sentence", "")
    err = room.submit_sentence(request.sid, sentence)
    if err:
        emit("error", {"message": err})
        return

    broadcast_room(room)


@socketio.on("kick_player")
def on_kick_player(data):
    target_sid = (data.get("target_id") or "").strip()
    if not target_sid:
        emit("error", {"message": "无效的玩家"})
        return

    room, err = manager.kick_player(request.sid, target_sid)
    if err:
        emit("error", {"message": err})
        return

    socketio.emit("kicked", {"message": "你已被房主移出房间"}, room=target_sid)
    if room:
        broadcast_room(room)


@socketio.on("play_again")
def on_play_again():
    room = manager.get_room_by_player(request.sid)
    if not room:
        emit("error", {"message": "你不在任何房间中"})
        return
    if not room.is_host(request.sid):
        emit("error", {"message": "只有房主可以再来一把"})
        return
    if room.phase != Phase.FINISHED:
        emit("error", {"message": "游戏尚未结束"})
        return

    room.reset_for_replay()
    broadcast_room(room)


@socketio.on("disconnect")
def on_disconnect():
    room, name = manager.mark_offline(request.sid)
    if room:
        leave_room(room.code)
        if name:
            socketio.emit("player_offline", {"name": name}, room=room.code)
        broadcast_room(room)


if __name__ == "__main__":
    socketio.run(app, host="0.0.0.0", port=5000, debug=True, allow_unsafe_werkzeug=True)
