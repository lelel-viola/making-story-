"""游戏状态与逻辑。"""

import random
import string
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from word_library import TOTAL_ROUNDS, WordPack, get_word_pack_label, get_words, normalize_word_pack


class Phase(str, Enum):
    LOBBY = "lobby"
    SETUP = "setup"
    PLAYING = "playing"
    FINISHED = "finished"


def generate_room_code(length: int = 6) -> str:
    return "".join(random.choices(string.ascii_uppercase + string.digits, k=length))


@dataclass
class SentenceEntry:
    round_num: int
    player_id: str
    player_name: str
    word: str
    sentence: str


@dataclass
class CharacterCard:
    id: str
    name: str
    age: Optional[int]
    notes: str
    created_by: str
    created_by_name: str


@dataclass
class ChatMessage:
    player_id: str
    player_name: str
    message: str


MAX_CHAT_MESSAGES = 100
MAX_REROLLS = 2


@dataclass
class GameRoom:
    code: str
    host_id: str
    max_players: int
    word_pack: WordPack = WordPack.CLASSIC
    players: dict = field(default_factory=dict)  # sid -> {id, name, is_host}
    phase: Phase = Phase.LOBBY
    setup_player_id: Optional[str] = None
    protagonist_age: Optional[int] = None
    protagonist_name: Optional[str] = None
    protagonist_notes: Optional[str] = None
    character_cards: list = field(default_factory=list)  # list of CharacterCard
    chat_messages: list = field(default_factory=list)  # list of ChatMessage
    total_rounds: int = TOTAL_ROUNDS
    current_round: int = 0
    turn_index: int = 0
    turn_order: list = field(default_factory=list)
    word_options: list = field(default_factory=list)
    selected_word: Optional[str] = None
    rerolls_remaining: int = MAX_REROLLS
    current_word: Optional[str] = None
    story: list = field(default_factory=list)  # list of SentenceEntry
    used_words: set = field(default_factory=set)

    def add_player(self, sid: str, name: str, is_host: bool = False) -> bool:
        if len(self.players) >= self.max_players:
            return False
        if sid in self.players:
            return True
        self.players[sid] = {"id": sid, "name": name, "is_host": is_host, "online": True}
        return True

    def mark_offline(self, sid: str) -> None:
        if sid in self.players:
            self.players[sid]["online"] = False

    def mark_online(self, sid: str) -> None:
        if sid in self.players:
            self.players[sid]["online"] = True

    def _migrate_player_sid(self, old_sid: str, new_sid: str) -> None:
        """将离线玩家的会话迁移到新连接。"""
        player = self.players.pop(old_sid)
        player["id"] = new_sid
        player["online"] = True
        self.players[new_sid] = player

        if self.host_id == old_sid:
            self.host_id = new_sid
        if self.setup_player_id == old_sid:
            self.setup_player_id = new_sid

        self.turn_order = [new_sid if s == old_sid else s for s in self.turn_order]

        for entry in self.story:
            if entry.player_id == old_sid:
                entry.player_id = new_sid

        for card in self.character_cards:
            if card.created_by == old_sid:
                card.created_by = new_sid

        for msg in self.chat_messages:
            if msg.player_id == old_sid:
                msg.player_id = new_sid

    def rejoin_by_name(self, new_sid: str, name: str) -> tuple[Optional[str], Optional[str]]:
        """同名玩家重连，返回 (old_sid, error)。"""
        name = name.strip()
        if not name:
            return None, "请输入昵称"

        old_sid = None
        for sid, p in self.players.items():
            if p["name"] == name and not p.get("online", True):
                old_sid = sid
                break

        if not old_sid:
            return None, "游戏已开始，无法加入。若曾参与本局，请用相同昵称重试"

        if new_sid == old_sid:
            self.mark_online(new_sid)
            return old_sid, None

        self._migrate_player_sid(old_sid, new_sid)
        return old_sid, None

    def remove_player(self, sid: str) -> None:
        self._handle_player_removed_from_game(sid)
        self.players.pop(sid, None)

    def _handle_player_removed_from_game(self, sid: str) -> None:
        """玩家被踢或离开时，调整进行中的游戏状态。"""
        if self.phase == Phase.SETUP and self.setup_player_id == sid:
            remaining = [s for s in self.players if s != sid]
            self.setup_player_id = random.choice(remaining) if remaining else None

        if sid not in self.turn_order:
            return

        idx = self.turn_order.index(sid)
        self.turn_order.remove(sid)

        if self.phase != Phase.PLAYING:
            return

        if idx < self.turn_index:
            self.turn_index -= 1
        elif idx == self.turn_index:
            if not self.turn_order:
                return
            if self.turn_index >= len(self.turn_order):
                if self.current_round >= self.total_rounds:
                    self.phase = Phase.FINISHED
                else:
                    self.current_round += 1
                    self._start_round()
            else:
                self._start_turn()

    def is_full(self) -> bool:
        return len(self.players) >= self.max_players

    def get_player_list(self) -> list:
        return list(self.players.values())

    def get_player_name(self, sid: str) -> str:
        p = self.players.get(sid)
        return p["name"] if p else "未知"

    def is_host(self, sid: str) -> bool:
        p = self.players.get(sid)
        return bool(p and p.get("is_host"))

    def all_ready(self) -> bool:
        return self.is_full()

    def start_setup(self) -> None:
        """人数满员后随机选一位玩家手动设定主角姓名和年龄。"""
        sids = list(self.players.keys())
        self.setup_player_id = random.choice(sids)
        self.phase = Phase.SETUP

    def set_protagonist(self, name: str, age: int, notes: str = "") -> Optional[str]:
        """设定主角信息，返回错误信息或 None。"""
        name = name.strip()
        notes = (notes or "").strip()
        if not name:
            return "请输入主角姓名"
        if age < 1 or age > 120:
            return "年龄需在 1-120 之间"
        self.protagonist_name = name
        self.protagonist_age = age
        self.protagonist_notes = notes or None
        self.phase = Phase.PLAYING
        self.current_round = 1
        self._start_round()
        return None

    def _next_card_id(self) -> str:
        return f"oc_{len(self.character_cards) + 1}_{random.randint(1000, 9999)}"

    def save_character_card(
        self,
        sid: str,
        card_id: Optional[str],
        name: str,
        age: Optional[int],
        notes: str,
    ) -> Optional[str]:
        """新增或更新人物卡，所有玩家均可编辑。"""
        if self.phase not in (Phase.PLAYING, Phase.FINISHED):
            return "当前无法编辑人物卡"
        name = name.strip()
        notes = (notes or "").strip()
        if not name:
            return "请输入角色姓名"
        if age is not None and (age < 1 or age > 120):
            return "年龄需在 1-120 之间"

        if card_id:
            for card in self.character_cards:
                if card.id == card_id:
                    card.name = name
                    card.age = age
                    card.notes = notes
                    return None
            return "人物卡不存在"

        self.character_cards.append(
            CharacterCard(
                id=self._next_card_id(),
                name=name,
                age=age,
                notes=notes,
                created_by=sid,
                created_by_name=self.get_player_name(sid),
            )
        )
        return None

    def _start_round(self) -> None:
        sids = list(self.players.keys())
        if self.current_round == 1:
            random.shuffle(sids)
            self.turn_order = sids
        self.turn_index = 0
        self._start_turn()

    def add_chat_message(self, sid: str, message: str) -> Optional[str]:
        message = message.strip()
        if not message:
            return "请输入发言内容"
        if len(message) > 200:
            return "发言不能超过 200 字"
        if sid not in self.players:
            return "你不在房间中"

        self.chat_messages.append(
            ChatMessage(
                player_id=sid,
                player_name=self.get_player_name(sid),
                message=message,
            )
        )
        if len(self.chat_messages) > MAX_CHAT_MESSAGES:
            self.chat_messages = self.chat_messages[-MAX_CHAT_MESSAGES:]
        return None

    def end_round_early(self) -> Optional[str]:
        """回合开始时提前结束：本轮结束后只剩最后一轮。"""
        if self.phase != Phase.PLAYING:
            return "当前不在游戏阶段"
        if self.turn_index != 0:
            return "只能在回合开始时提前结束"
        if self.current_round >= self.total_rounds:
            return "已经是最后一轮"
        self.total_rounds = self.current_round + 1
        return None

    def extend_round(self) -> Optional[str]:
        """随时延长一局回合。"""
        if self.phase != Phase.PLAYING:
            return "当前不在游戏阶段"
        self.total_rounds += 1
        return None

    def _pick_random_word(self) -> str:
        words = get_words(self.word_pack)
        available = [w for w in words if w not in self.used_words]
        if not available:
            available = words.copy()
            self.used_words.clear()
        word = random.choice(available)
        self.used_words.add(word)
        return word

    def _start_turn(self) -> None:
        self.word_options = []
        self.selected_word = None
        self.rerolls_remaining = MAX_REROLLS
        word = self._pick_random_word()
        self.word_options.append(word)
        self.selected_word = word
        self.current_word = word

    def reroll_word(self, sid: str) -> Optional[str]:
        if self.phase != Phase.PLAYING:
            return "当前不在游戏阶段"
        if sid != self.current_turn_player_id():
            return "还没轮到你"
        if self.rerolls_remaining <= 0:
            return "最多再抽两次词"

        self.rerolls_remaining -= 1
        word = self._pick_random_word()
        self.word_options.append(word)
        self.selected_word = word
        self.current_word = word
        return None

    def select_word(self, sid: str, word: str) -> Optional[str]:
        if self.phase != Phase.PLAYING:
            return "当前不在游戏阶段"
        if sid != self.current_turn_player_id():
            return "还没轮到你"
        if word not in self.word_options:
            return "无效的词"

        self.selected_word = word
        self.current_word = word
        return None

    def current_turn_player_id(self) -> Optional[str]:
        if not self.turn_order or self.turn_index >= len(self.turn_order):
            return None
        return self.turn_order[self.turn_index]

    def submit_sentence(self, sid: str, sentence: str) -> Optional[str]:
        """提交造句，返回错误信息或 None 表示成功。"""
        if self.phase != Phase.PLAYING:
            return "当前不在游戏阶段"
        if sid != self.current_turn_player_id():
            return "还没轮到你"
        if not sentence.strip():
            return "请输入句子"
        if not self.selected_word:
            return "请先选择一个词"

        entry = SentenceEntry(
            round_num=self.current_round,
            player_id=sid,
            player_name=self.get_player_name(sid),
            word=self.selected_word,
            sentence=sentence.strip(),
        )
        self.story.append(entry)
        self.turn_index += 1

        if self.turn_index >= len(self.turn_order):
            if self.current_round >= self.total_rounds:
                self.phase = Phase.FINISHED
            else:
                self.current_round += 1
                self._start_round()
        else:
            self._start_turn()
        return None

    def reset_for_replay(self) -> None:
        self.phase = Phase.LOBBY
        self.setup_player_id = None
        self.protagonist_age = None
        self.protagonist_name = None
        self.protagonist_notes = None
        self.character_cards = []
        self.chat_messages = []
        self.total_rounds = TOTAL_ROUNDS
        self.current_round = 0
        self.turn_index = 0
        self.turn_order = []
        self.word_options = []
        self.selected_word = None
        self.rerolls_remaining = MAX_REROLLS
        self.current_word = None
        self.story = []
        self.used_words = set()

    def to_public_state(self) -> dict:
        current_sid = self.current_turn_player_id()
        return {
            "code": self.code,
            "phase": self.phase.value,
            "max_players": self.max_players,
            "word_pack": self.word_pack.value,
            "word_pack_label": get_word_pack_label(self.word_pack),
            "player_count": len(self.players),
            "players": self.get_player_list(),
            "chat_messages": [
                {
                    "player_name": m.player_name,
                    "message": m.message,
                }
                for m in self.chat_messages
            ],
            "setup_player_id": self.setup_player_id,
            "setup_player_name": self.get_player_name(self.setup_player_id) if self.setup_player_id else None,
            "protagonist_age": self.protagonist_age,
            "protagonist_name": self.protagonist_name,
            "protagonist_notes": self.protagonist_notes,
            "character_cards": [
                {
                    "id": c.id,
                    "name": c.name,
                    "age": c.age,
                    "notes": c.notes,
                    "created_by_name": c.created_by_name,
                }
                for c in self.character_cards
            ],
            "current_round": self.current_round,
            "total_rounds": self.total_rounds,
            "is_last_round": self.current_round == self.total_rounds and self.phase == Phase.PLAYING,
            "can_end_round_early": (
                self.phase == Phase.PLAYING
                and self.turn_index == 0
                and self.current_round < self.total_rounds
            ),
            "turn_index": self.turn_index,
            "current_turn_player_id": current_sid,
            "current_turn_player_name": self.get_player_name(current_sid) if current_sid else None,
            "current_word": self.current_word,
            "word_options": self.word_options,
            "selected_word": self.selected_word,
            "rerolls_remaining": self.rerolls_remaining,
            "story": [
                {
                    "round": e.round_num,
                    "player_name": e.player_name,
                    "word": e.word,
                    "sentence": e.sentence,
                }
                for e in self.story
            ],
        }


class GameManager:
    def __init__(self):
        self.rooms: dict[str, GameRoom] = {}
        self.player_room: dict[str, str] = {}  # sid -> room_code

    def create_room(
        self, host_sid: str, host_name: str, max_players: int, word_pack: str = "classic"
    ) -> GameRoom:
        code = generate_room_code()
        while code in self.rooms:
            code = generate_room_code()
        room = GameRoom(
            code=code,
            host_id=host_sid,
            max_players=max_players,
            word_pack=normalize_word_pack(word_pack),
        )
        room.add_player(host_sid, host_name, is_host=True)
        self.rooms[code] = room
        self.player_room[host_sid] = code
        return room

    def join_room(self, sid: str, name: str, code: str) -> tuple[Optional[GameRoom], Optional[str], bool]:
        room = self.rooms.get(code.upper())
        if not room:
            return None, "房间不存在", False

        if room.phase == Phase.LOBBY:
            if not room.add_player(sid, name):
                return None, "房间已满", False
            self.player_room[sid] = code.upper()
            return room, None, False

        old_sid, err = room.rejoin_by_name(sid, name)
        if err:
            return None, err, False

        if old_sid:
            self.player_room.pop(old_sid, None)
        self.player_room[sid] = code.upper()
        return room, None, True

    def get_room_by_player(self, sid: str) -> Optional[GameRoom]:
        code = self.player_room.get(sid)
        if not code:
            return None
        return self.rooms.get(code)

    def leave_room(self, sid: str) -> Optional[GameRoom]:
        code = self.player_room.pop(sid, None)
        if not code:
            return None
        room = self.rooms.get(code)
        if not room:
            return None
        room.remove_player(sid)
        if not room.players:
            del self.rooms[code]
            return None
        if sid == room.host_id and room.players:
            new_host_sid = next(iter(room.players))
            room.host_id = new_host_sid
            room.players[new_host_sid]["is_host"] = True
        return room

    def kick_player(self, host_sid: str, target_sid: str) -> tuple[Optional[GameRoom], Optional[str]]:
        room = self.get_room_by_player(host_sid)
        if not room:
            return None, "你不在任何房间中"
        if not room.is_host(host_sid):
            return None, "只有房主可以踢人"
        if target_sid == host_sid:
            return None, "不能踢出自己"
        if target_sid not in room.players:
            return None, "该玩家不在房间中"

        room.remove_player(target_sid)
        self.player_room.pop(target_sid, None)
        if not room.players:
            del self.rooms[room.code]
            return None, None
        return room, None

    def mark_offline(self, sid: str) -> tuple[Optional[GameRoom], Optional[str]]:
        code = self.player_room.get(sid)
        if not code:
            return None, None
        room = self.rooms.get(code)
        if not room or sid not in room.players:
            self.player_room.pop(sid, None)
            return None, None
        name = room.get_player_name(sid)
        room.mark_offline(sid)
        return room, name
