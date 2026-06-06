(function () {
  "use strict";

  let socket = null;
  let mySid = null;
  let isHost = false;
  let state = null;

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => document.querySelectorAll(sel);

  function showScreen(id) {
    $$(".screen").forEach((s) => s.classList.remove("active"));
    const el = document.getElementById(id);
    if (el) el.classList.add("active");
  }

  function setStatus(type, message) {
    const bar = $("#status-bar");
    if (!bar) return;
    bar.className = "status-bar " + type;
    bar.textContent = message;
  }

  function showToast(msg) {
    const t = $("#toast");
    t.textContent = msg;
    t.classList.remove("hidden");
    setTimeout(() => t.classList.add("hidden"), 2800);
  }

  const SESSION_KEY = "story_game_session";

  function saveSession(code, name) {
    if (!code || !name) return;
    localStorage.setItem(SESSION_KEY, JSON.stringify({ code, name }));
  }

  function clearSession() {
    localStorage.removeItem(SESSION_KEY);
  }

  function getInviteJoinCode() {
    return (document.body.dataset.joinCode || $("#input-code").value || "")
      .trim()
      .toUpperCase();
  }

  function getActivePlayerName() {
    const inviteScreen = document.getElementById("screen-invite-join");
    if (inviteScreen && inviteScreen.classList.contains("active")) {
      return ($("#input-name-invite")?.value || "").trim();
    }
    return ($("#input-name")?.value || "").trim();
  }

  function doJoinRoom(name, code) {
    if (!socket || !socket.connected) {
      showToast("未连接服务器，请先运行 python app.py");
      return;
    }
    if (!name) {
      showToast("请输入昵称");
      return;
    }
    if (!code) {
      showToast("请输入房间号");
      return;
    }
    socket.emit("join_room", { name, code });
  }

  function setupInviteJoinScreen() {
    const code = getInviteJoinCode();
    if (!code) return false;

    $("#invite-room-code").textContent = code;
    $("#input-code").value = code;
    showScreen("screen-invite-join");
    setTimeout(() => $("#input-name-invite")?.focus(), 100);
    return true;
  }

  function tryRejoinFromSaved() {
    if (!socket || !socket.connected) return;
    const code = getInviteJoinCode();
    if (!code) return;

    let saved = null;
    try {
      saved = JSON.parse(localStorage.getItem(SESSION_KEY) || "null");
    } catch {
      saved = null;
    }
    if (!saved || saved.code !== code || !saved.name) return;

    if ($("#input-name-invite")) $("#input-name-invite").value = saved.name;
    if ($("#input-name")) $("#input-name").value = saved.name;
    $("#input-code").value = code;
    socket.emit("join_room", { name: saved.name, code });
  }

  function getInviteLink(code) {
    const base = window.location.origin;
    return `${base}/join/${code}`;
  }

  function renderPlayerList(container, players, activeId, options = {}) {
    if (!container) return;
    const { showKick = false } = options;
    container.innerHTML = "";
    (players || []).forEach((p) => {
      const li = document.createElement("li");
      const nameSpan = document.createElement("span");
      nameSpan.className = "player-name";
      nameSpan.textContent = p.name;
      li.appendChild(nameSpan);

      const badges = document.createElement("span");
      badges.className = "player-badges";

      if (p.is_host) {
        const hostBadge = document.createElement("span");
        hostBadge.className = "badge host-badge";
        hostBadge.textContent = "房主";
        badges.appendChild(hostBadge);
      }

      if (p.online === false) {
        const offlineBadge = document.createElement("span");
        offlineBadge.className = "badge offline-badge";
        offlineBadge.textContent = "离线";
        badges.appendChild(offlineBadge);
      }

      if (showKick && isHost && p.id !== mySid && !p.is_host) {
        const kickBtn = document.createElement("button");
        kickBtn.type = "button";
        kickBtn.className = "btn-kick";
        kickBtn.textContent = "踢出";
        kickBtn.addEventListener("click", () => {
          socket.emit("kick_player", { target_id: p.id });
        });
        badges.appendChild(kickBtn);
      }

      li.appendChild(badges);
      if (p.is_host) li.classList.add("host");
      if (p.id === activeId) li.classList.add("active-turn");
      if (p.online === false) li.classList.add("offline");
      container.appendChild(li);
    });
  }

  function renderChat(messages) {
    const container = $("#chat-messages");
    if (!container) return;
    const atBottom =
      container.scrollHeight - container.scrollTop - container.clientHeight < 40;

    if (!messages || messages.length === 0) {
      container.innerHTML = '<p class="empty-story">暂无发言，随便聊聊吧</p>';
      return;
    }

    container.innerHTML = messages
      .map(
        (m) => `
      <div class="chat-message">
        <span class="chat-name">${escapeHtml(m.player_name)}</span>
        <span class="chat-text">${escapeHtml(m.message)}</span>
      </div>`
      )
      .join("");

    if (atBottom) {
      container.scrollTop = container.scrollHeight;
    }
  }

  function setChatPanelVisible(visible) {
    const panel = $("#chat-panel");
    if (panel) panel.classList.toggle("hidden", !visible);
  }

  function updateRoomCodeDisplay(code) {
    const badge = $("#room-code-badge");
    const headerCode = $("#header-room-code");
    const gameCode = $("#game-room-code");
    if (headerCode) headerCode.textContent = code || "------";
    if (gameCode) gameCode.textContent = code || "";
    if (badge) badge.classList.toggle("hidden", !code);
  }

  function renderWordOptions(s) {
    const container = $("#word-options");
    const rerollsEl = $("#rerolls-left");
    const rerollBtn = $("#btn-reroll");
    if (!container) return;

    const options = s.word_options || [];
    const selected = s.selected_word;

    container.innerHTML = options
      .map(
        (word) => `
      <button type="button" class="word-option${word === selected ? " selected" : ""}" data-word="${escapeHtml(word)}">
        ${escapeHtml(word)}
      </button>`
      )
      .join("");

    container.querySelectorAll(".word-option").forEach((btn) => {
      btn.addEventListener("click", () => {
        socket.emit("select_word", { word: btn.dataset.word });
      });
    });

    if (rerollsEl) rerollsEl.textContent = s.rerolls_remaining ?? 0;
    if (rerollBtn) rerollBtn.disabled = (s.rerolls_remaining ?? 0) <= 0;
  }

  function updateHostRoundControls(s) {
    const controls = $("#host-round-controls");
    const endBtn = $("#btn-end-round-early");
    if (!controls) return;

    if (isHost && s.phase === "playing") {
      controls.classList.remove("hidden");
      if (endBtn) {
        endBtn.disabled = !s.can_end_round_early;
        endBtn.title = s.can_end_round_early
          ? "本轮结束后只剩最后一轮"
          : "只能在回合开始时使用";
      }
    } else {
      controls.classList.add("hidden");
    }
  }

  function renderStory(container, story) {
    if (!container) return;
    if (!story || story.length === 0) {
      container.innerHTML = '<p class="empty-story">故事尚未开始...</p>';
      return;
    }
    container.innerHTML = story
      .map(
        (e) => `
      <div class="story-entry">
        <div class="meta">第 ${e.round} 轮 · ${escapeHtml(e.player_name)} · 词：<span class="word">${escapeHtml(e.word)}</span></div>
        <div class="sentence">${escapeHtml(e.sentence)}</div>
      </div>`
      )
      .join("");
    container.scrollTop = container.scrollHeight;
  }

  function sentenceUsesWord(sentence, word) {
    if (!word) return true;
    return [...word].some((char) => sentence.includes(char));
  }

  function showWordConfirmModal() {
    $("#word-confirm-modal").classList.remove("hidden");
  }

  function hideWordConfirmModal() {
    $("#word-confirm-modal").classList.add("hidden");
  }

  function submitSentence(sentence) {
    socket.emit("submit_sentence", { sentence });
    $("#input-sentence").value = "";
    resetTurnCardForm();
  }

  function escapeHtml(text) {
    const d = document.createElement("div");
    d.textContent = text;
    return d.innerHTML;
  }

  function hideCardEditor() {
    const editor = $("#card-editor");
    if (editor) editor.classList.add("hidden");
    $("#edit-card-id").value = "";
    $("#edit-card-name").value = "";
    $("#edit-card-age").value = "";
    $("#edit-card-notes").value = "";
  }

  function showCardEditor(card) {
    const editor = $("#card-editor");
    if (!editor) return;
    editor.classList.remove("hidden");
    $("#edit-card-id").value = card ? card.id : "";
    $("#edit-card-name").value = card ? card.name : "";
    $("#edit-card-age").value = card && card.age != null ? card.age : "";
    $("#edit-card-notes").value = card ? card.notes || "" : "";
    $("#edit-card-name").focus();
  }

  function renderCharacterCards(cards) {
    const list = $("#character-cards-list");
    if (!list) return;

    if (!cards || cards.length === 0) {
      list.innerHTML = '<p class="empty-story">暂无人物卡，可在自己的回合或点击「新建」添加</p>';
      return;
    }

    list.innerHTML = cards
      .map(
        (c) => `
      <div class="character-card" data-id="${escapeHtml(c.id)}">
        <div class="card-top">
          <strong class="card-name">${escapeHtml(c.name)}</strong>
          ${c.age != null ? `<span class="card-age">${c.age} 岁</span>` : ""}
        </div>
        ${c.notes ? `<p class="card-notes">${escapeHtml(c.notes)}</p>` : ""}
        <div class="card-meta">创建者：${escapeHtml(c.created_by_name)}</div>
        <button type="button" class="btn-edit-card">编辑</button>
      </div>`
      )
      .join("");

    list.querySelectorAll(".btn-edit-card").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = btn.closest(".character-card").dataset.id;
        const card = (cards || []).find((c) => c.id === id);
        if (card) showCardEditor(card);
      });
    });
  }

  function saveCharacterCard(cardId, name, age, notes) {
    if (!socket) return;
    socket.emit("save_character_card", {
      card_id: cardId || null,
      name,
      age: age === "" || age == null ? null : age,
      notes: notes || "",
    });
  }

  function resetTurnCardForm() {
    const toggle = $("#toggle-add-card");
    const form = $("#turn-card-form");
    if (toggle) toggle.checked = false;
    if (form) form.classList.add("hidden");
    const nameEl = $("#turn-card-name");
    const ageEl = $("#turn-card-age");
    const notesEl = $("#turn-card-notes");
    if (nameEl) nameEl.value = "";
    if (ageEl) ageEl.value = "";
    if (notesEl) notesEl.value = "";
  }

  function updateUI(s) {
    state = s;

    const inRoom = s.phase !== "entry";
    setChatPanelVisible(s.phase !== "entry");
    updateRoomCodeDisplay(s.code);
    renderChat(s.chat_messages || []);

    switch (s.phase) {
      case "lobby":
        showScreen("screen-lobby");
        $("#lobby-code").textContent = s.code;
        $("#lobby-count").textContent = `${s.player_count}/${s.max_players}`;
        const packEl = $("#lobby-word-pack");
        if (packEl) {
          packEl.textContent = s.word_pack_label ? `词库：${s.word_pack_label}` : "";
          packEl.classList.toggle("wild", s.word_pack === "wild");
        }
        renderPlayerList($("#lobby-players"), s.players, null, { showKick: true });

        if (isHost) {
          $("#btn-start").classList.remove("hidden");
          $("#lobby-wait").classList.add("hidden");
          $("#btn-start").disabled = s.player_count < s.max_players;
          $("#btn-start").textContent =
            s.player_count < s.max_players
              ? `还需 ${s.max_players - s.player_count} 人`
              : "开始游戏";
        } else {
          $("#btn-start").classList.add("hidden");
          $("#lobby-wait").classList.remove("hidden");
        }
        break;

      case "setup":
        showScreen("screen-setup");
        $("#setup-player-name").textContent = s.setup_player_name || "";
        if (s.setup_player_id === mySid) {
          $("#setup-assign").textContent = "你被选中来设定主角，请填写姓名和年龄！";
          $("#setup-input-area").classList.remove("hidden");
          $("#setup-wait").classList.add("hidden");
        } else {
          $("#setup-assign").textContent = `${s.setup_player_name} 正在设定主角...`;
          $("#setup-input-area").classList.add("hidden");
          $("#setup-wait").classList.remove("hidden");
        }
        break;

      case "playing":
        showScreen("screen-game");
        updateHostRoundControls(s);
        $("#game-protagonist").textContent = s.protagonist_name;
        $("#game-age").textContent = s.protagonist_age;
        const notesEl = $("#game-protagonist-notes");
        if (s.protagonist_notes) {
          notesEl.textContent = ` · ${s.protagonist_notes}`;
          notesEl.classList.remove("hidden");
        } else {
          notesEl.textContent = "";
          notesEl.classList.add("hidden");
        }
        $("#game-round").textContent = s.current_round;
        $("#game-total-rounds").textContent = s.total_rounds;

        if (s.is_last_round) {
          $("#last-round-banner").classList.remove("hidden");
        } else {
          $("#last-round-banner").classList.add("hidden");
        }

        renderStory($("#story-content"), s.story);
        renderCharacterCards(s.character_cards);
        renderPlayerList($("#game-players"), s.players, s.current_turn_player_id, { showKick: true });

        $("#turn-player").textContent = s.current_turn_player_name;
        $("#turn-word").textContent = s.selected_word || s.current_word || "";
        $("#wait-player").textContent = s.current_turn_player_name;

        if (s.current_turn_player_id === mySid) {
          $("#turn-input-area").classList.remove("hidden");
          $("#turn-wait").classList.add("hidden");
          renderWordOptions(s);
        } else {
          $("#turn-input-area").classList.add("hidden");
          $("#turn-wait").classList.remove("hidden");
          const sentenceInput = $("#input-sentence");
          if (sentenceInput) sentenceInput.value = "";
          resetTurnCardForm();
        }
        break;

      case "finished":
        showScreen("screen-finished");
        $("#finish-protagonist").textContent =
          `${s.protagonist_name}（${s.protagonist_age} 岁）`;
        renderStory($("#finish-story"), s.story);

        if (isHost) {
          $("#btn-replay").classList.remove("hidden");
          $("#finish-wait").classList.add("hidden");
        } else {
          $("#btn-replay").classList.add("hidden");
          $("#finish-wait").classList.remove("hidden");
        }
        break;
    }
  }

  function initSocket() {
    if (typeof io === "undefined") {
      setStatus("error", "Socket.IO 脚本加载失败，请刷新页面重试");
      showToast("Socket.IO 加载失败，请刷新页面");
      return;
    }

    socket = io({ transports: ["websocket", "polling"] });

    socket.on("connect", () => {
      mySid = socket.id;
      setStatus("ok", "已连接");
      tryRejoinFromSaved();
    });

    socket.on("disconnect", () => {
      setStatus("warn", "连接已断开，正在重连...");
    });

    socket.on("connect_error", () => {
      setStatus("error", "无法连接服务器，请确认已运行 python app.py");
    });

    socket.on("connected", (data) => {
      mySid = data.sid;
    });

    socket.on("room_joined", (data) => {
      isHost = data.is_host;
      const name = getActivePlayerName() || $("#input-name-invite")?.value.trim() || $("#input-name")?.value.trim();
      if (data.code && name) saveSession(data.code, name);
      if (data.rejoined) showToast("已重新加入游戏");
    });

    socket.on("game_state", (s) => {
      updateUI(s);
    });

    socket.on("error", (data) => {
      showToast(data.message || "操作失败");
    });

    socket.on("player_offline", (data) => {
      showToast(`${data.name || "有玩家"} 已离线`);
    });

    socket.on("player_online", (data) => {
      showToast(`${data.name || "有玩家"} 已重新上线`);
    });

    socket.on("kicked", (data) => {
      isHost = false;
      state = null;
      clearSession();
      setChatPanelVisible(false);
      updateRoomCodeDisplay(null);
      showToast(data.message || "你已被移出房间");
      if (getInviteJoinCode()) {
        setupInviteJoinScreen();
      } else {
        showScreen("screen-entry");
      }
    });
  }

  async function copyText(text, successMsg) {
    try {
      await navigator.clipboard.writeText(text);
      showToast(successMsg);
    } catch {
      showToast(text);
    }
  }

  function bindEvents() {
    $("#btn-create").addEventListener("click", () => {
      if (!socket || !socket.connected) {
        showToast("未连接服务器，请先运行 python app.py");
        return;
      }
      const name = $("#input-name").value.trim();
      const maxPlayers = parseInt($("#select-players").value, 10);
      const wordPack = $("#select-word-pack").value;
      if (!name) {
        showToast("请输入昵称");
        return;
      }
      socket.emit("create_room", { name, max_players: maxPlayers, word_pack: wordPack });
    });

    $("#btn-join").addEventListener("click", () => {
      doJoinRoom($("#input-name").value.trim(), $("#input-code").value.trim().toUpperCase());
    });

    $("#btn-join-invite").addEventListener("click", () => {
      doJoinRoom($("#input-name-invite").value.trim(), getInviteJoinCode());
    });

    $("#input-name-invite").addEventListener("keydown", (e) => {
      if (e.key === "Enter") $("#btn-join-invite").click();
    });

    $("#btn-start").addEventListener("click", () => {
      socket.emit("start_game");
    });

    $("#btn-copy-code").addEventListener("click", async () => {
      const code = (state && state.code) || $("#lobby-code").textContent;
      if (!code || code === "------") return;
      await copyText(code, "房间号已复制");
    });

    $("#btn-copy-link").addEventListener("click", async () => {
      const code = (state && state.code) || $("#lobby-code").textContent;
      if (!code || code === "------") return;
      await copyText(getInviteLink(code), "邀请链接已复制，可直接发给微信好友");
    });

    $("#btn-set-protagonist").addEventListener("click", () => {
      const name = $("#input-protagonist-name").value.trim();
      const age = parseInt($("#input-protagonist-age").value, 10);
      if (!name) {
        showToast("请输入主角姓名");
        return;
      }
      if (!age || age < 1 || age > 120) {
        showToast("请输入 1-120 之间的年龄");
        return;
      }
      socket.emit("set_protagonist", {
        name,
        age,
        notes: $("#input-protagonist-notes").value.trim(),
      });
    });

    $("#btn-submit").addEventListener("click", () => {
      const sentence = $("#input-sentence").value.trim();
      if (!sentence) {
        showToast("请输入句子");
        return;
      }
      const word = state && (state.selected_word || state.current_word);
      if (!sentenceUsesWord(sentence, word)) {
        showWordConfirmModal();
        return;
      }
      submitSentence(sentence);
    });

    $("#btn-confirm-submit").addEventListener("click", () => {
      hideWordConfirmModal();
      const sentence = $("#input-sentence").value.trim();
      if (sentence) submitSentence(sentence);
    });

    $("#btn-cancel-submit").addEventListener("click", () => {
      hideWordConfirmModal();
    });

    $("#word-confirm-modal .modal-backdrop").addEventListener("click", () => {
      hideWordConfirmModal();
    });

    $("#toggle-add-card").addEventListener("change", (e) => {
      const form = $("#turn-card-form");
      if (e.target.checked) {
        form.classList.remove("hidden");
      } else {
        form.classList.add("hidden");
      }
    });

    $("#btn-add-turn-card").addEventListener("click", () => {
      const name = $("#turn-card-name").value.trim();
      const ageRaw = $("#turn-card-age").value.trim();
      const notes = $("#turn-card-notes").value.trim();
      if (!name) {
        showToast("请输入角色姓名");
        return;
      }
      const age = ageRaw === "" ? null : parseInt(ageRaw, 10);
      if (ageRaw !== "" && (!age || age < 1 || age > 120)) {
        showToast("请输入 1-120 之间的年龄");
        return;
      }
      saveCharacterCard(null, name, age, notes);
      resetTurnCardForm();
    });

    $("#btn-new-card").addEventListener("click", () => {
      showCardEditor(null);
    });

    $("#btn-save-card").addEventListener("click", () => {
      const cardId = $("#edit-card-id").value.trim();
      const name = $("#edit-card-name").value.trim();
      const ageRaw = $("#edit-card-age").value.trim();
      const notes = $("#edit-card-notes").value.trim();
      if (!name) {
        showToast("请输入角色姓名");
        return;
      }
      const age = ageRaw === "" ? null : parseInt(ageRaw, 10);
      if (ageRaw !== "" && (!age || age < 1 || age > 120)) {
        showToast("请输入 1-120 之间的年龄");
        return;
      }
      saveCharacterCard(cardId || null, name, age, notes);
      hideCardEditor();
    });

    $("#btn-cancel-card").addEventListener("click", () => {
      hideCardEditor();
    });

    $("#btn-replay").addEventListener("click", () => {
      socket.emit("play_again");
    });

    $("#btn-send-chat").addEventListener("click", () => {
      const message = $("#input-chat").value.trim();
      if (!message) return;
      socket.emit("send_chat", { message });
      $("#input-chat").value = "";
    });

    $("#input-chat").addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        $("#btn-send-chat").click();
      }
    });

    $("#btn-reroll").addEventListener("click", () => {
      socket.emit("reroll_word");
    });

    $("#btn-end-round-early").addEventListener("click", () => {
      if (!confirm("提前结束后，本轮玩完即进入最后一轮，确定吗？")) return;
      socket.emit("end_round_early");
    });

    $("#btn-extend-round").addEventListener("click", () => {
      socket.emit("extend_round");
    });

    $("#input-sentence").addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        $("#btn-submit").click();
      }
    });

    $("#input-protagonist-name").addEventListener("keydown", (e) => {
      if (e.key === "Enter") $("#btn-set-protagonist").click();
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    bindEvents();
    initSocket();
    if (!setupInviteJoinScreen()) {
      showScreen("screen-entry");
    }
  });
})();
