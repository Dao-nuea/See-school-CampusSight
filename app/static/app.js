/* CampusSight frontend: sessions, SSE chat, image upload, speech, accessibility. */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const SETTINGS_KEY = "campusSightSettings";
  const LAST_SESSION_KEY = "campusSightLastSessionId";

  const state = {
    sessions: [],
    currentSessionId: null,
    sending: false,
    uploading: false,
    imageId: null,
    imageUrl: null,
    imagePreviewSrc: null,
    imageName: null,
    imageObjectUrl: null,
    recognition: null,
    recognizing: false,
    voiceUsed: false,
    voiceBase: "",
    errorShown: false,
    speaking: false,
    currentUtterance: null,
    lastAssistantText: "",
    autoRead: true,
    rate: 1.0,
    largeText: false,
    highContrast: false,
    abortController: null,
  };

  const SpeechRecognitionCtor = window.SpeechRecognition || window.webkitSpeechRecognition || null;
  const ttsSupported = "speechSynthesis" in window && "SpeechSynthesisUtterance" in window;
  const TOOL_LABELS = {
    get_weather: "天气",
    get_accessible_route: "校园路线",
    search_campus_knowledge: "校园知识",
  };
  const SPEECH_ERRORS = {
    "not-allowed": "麦克风权限被拒绝，请允许麦克风或改用文字输入。",
    "service-not-allowed": "浏览器不允许使用语音识别，请改用文字输入。",
    "no-speech": "没有听到声音，请再试一次或使用文字输入。",
    "audio-capture": "没有检测到麦克风，请检查设备。",
    "network": "语音识别网络服务不可用，请检查网络或改用文字输入。",
    "aborted": "语音识别已取消。",
  };

  let voices = [];

  function setStatus(text, isError) {
    const el = $("tool-status");
    el.textContent = text || "";
    el.classList.toggle("error", Boolean(isError));
  }

  function setHint(text) {
    $("voice-hint").textContent = text || "";
  }

  function loadSettings() {
    try {
      const saved = JSON.parse(localStorage.getItem(SETTINGS_KEY) || "{}");
      if (typeof saved.autoRead === "boolean") state.autoRead = saved.autoRead;
      if (Number.isFinite(Number(saved.rate))) {
        state.rate = Math.min(1.5, Math.max(0.8, Number(saved.rate)));
      }
      state.largeText = Boolean(saved.largeText);
      state.highContrast = Boolean(saved.highContrast);
    } catch (_err) {
      // Ignore invalid localStorage; defaults remain.
    }
  }

  function saveSettings() {
    try {
      localStorage.setItem(SETTINGS_KEY, JSON.stringify({
        autoRead: state.autoRead,
        rate: state.rate,
        largeText: state.largeText,
        highContrast: state.highContrast,
      }));
    } catch (_err) {
      // Private mode or storage disabled; settings still work for this page.
    }
  }

  function applySettings() {
    document.documentElement.classList.toggle("high-contrast", state.highContrast);
    document.documentElement.classList.toggle("large-text", state.largeText);
    $("auto-read-toggle").checked = state.autoRead;
    $("rate-slider").value = String(state.rate);
    $("rate-value").textContent = state.rate.toFixed(1);
    $("contrast-toggle").setAttribute("aria-pressed", String(state.highContrast));
    $("large-text-toggle").setAttribute("aria-pressed", String(state.largeText));
  }

  function updateSpeechUI() {
    const busy = state.sending || state.uploading;
    const ttsUnavailable = !ttsSupported;
    $("auto-read-toggle").disabled = ttsUnavailable;
    $("rate-slider").disabled = ttsUnavailable;
    $("replay-btn").disabled = ttsUnavailable || busy || !state.lastAssistantText;
    $("stop-btn").disabled = ttsUnavailable || !state.speaking;
    if (!ttsSupported) {
      $("auto-read-toggle").title = "当前浏览器不支持朗读";
      $("rate-slider").title = "当前浏览器不支持朗读";
    }
    $("voice-btn").disabled = !SpeechRecognitionCtor || busy;
    $("voice-btn").textContent = state.recognizing ? "结束语音" : "语音提问";
    $("voice-btn").setAttribute("aria-pressed", String(state.recognizing));
  }

  function setBusyControls() {
    const busy = state.sending || state.uploading;
    $("send-btn").disabled = busy;
    $("send-btn").textContent = state.sending ? "生成中…" : "发送";
    $("message-input").disabled = state.sending;
    $("clear-input-btn").disabled = state.sending;
    $("camera-btn").disabled = busy;
    $("choose-image-btn").disabled = busy;
    $("new-session-btn").disabled = busy;
    $("chat-log").setAttribute("aria-busy", String(state.sending));
    updateSpeechUI();
    renderImagePreview();
  }

  async function api(path, options) {
    const response = await fetch(path, options || {});
    if (!response.ok) {
      let message = "请求失败，请稍后重试。";
      try {
        const payload = await response.json();
        if (payload && payload.detail) {
          if (typeof payload.detail === "string") message = payload.detail;
          else if (payload.detail.message) message = payload.detail.message;
        }
      } catch (_err) {
        // Keep generic message.
      }
      throw new Error(message);
    }
    if (response.status === 204) return null;
    return response.json();
  }

  function formatTime(value) {
    if (!value) return "";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "";
    return date.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" });
  }

  function scrollToBottom() {
    const log = $("chat-log");
    log.scrollTop = log.scrollHeight;
  }

  function appendTrace(node, trace) {
    if (!trace || !trace.length) return;
    const details = document.createElement("details");
    details.className = "trace";
    const summary = document.createElement("summary");
    summary.textContent = `查看工具调用（${trace.length}）`;
    const pre = document.createElement("pre");
    pre.textContent = trace.map((item) => {
      const status = item.ok ? "成功" : "失败";
      return `${item.name}：${status} — ${item.summary || ""}`;
    }).join("\n");
    details.append(summary, pre);
    node.append(details);
  }

  function createMessageElement(message) {
    const article = document.createElement("article");
    article.className = `message ${message.role === "user" ? "user" : "assistant"}`;
    if (message.id != null) article.dataset.messageId = String(message.id);

    const meta = document.createElement("div");
    meta.className = "message-meta";
    const author = document.createElement("span");
    author.className = "message-author";
    author.textContent = message.role === "user" ? "你" : "看见校园";
    const time = document.createElement("span");
    time.textContent = formatTime(message.created_at);
    meta.append(author, time);

    const text = document.createElement("div");
    text.className = "message-text";
    text.textContent = message.content || "";

    article.append(meta, text);

    if (message.image_url) {
      const img = document.createElement("img");
      img.className = "message-image";
      img.src = message.image_url;
      img.alt = message.role === "user" ? "你发送的图片" : "回答关联图片";
      img.loading = "lazy";
      article.append(img);
    }

    if (message.role === "assistant") {
      appendTrace(article, message.tool_trace || []);
      const actions = document.createElement("div");
      actions.className = "message-actions";
      const readButton = document.createElement("button");
      readButton.type = "button";
      readButton.className = "mini-button";
      readButton.textContent = "朗读这条";
      readButton.addEventListener("click", () => speak(text.textContent || ""));
      actions.append(readButton);
      article.append(actions);
    }
    return article;
  }

  function renderMessages(messages) {
    const log = $("chat-log");
    log.textContent = "";
    if (!messages.length) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      const strong = document.createElement("strong");
      strong.textContent = "开始对话";
      const p = document.createElement("p");
      p.textContent = "可以点击“语音提问”说话，或点击“拍照/选图”上传图片。也可以试试：今天去图书馆要带伞吗？从图书馆到教学楼怎么走？";
      empty.append(strong, p);
      log.append(empty);
      return;
    }
    for (const message of messages) log.append(createMessageElement(message));
    scrollToBottom();
  }

  function renderSessionList() {
    const list = $("session-list");
    list.textContent = "";
    for (const session of state.sessions) {
      const li = document.createElement("li");
      li.className = `session-item${session.id === state.currentSessionId ? " active" : ""}`;

      const open = document.createElement("button");
      open.type = "button";
      open.className = "session-open";
      open.textContent = session.title || "新对话";
      open.title = session.title || "新对话";
      if (session.id === state.currentSessionId) open.setAttribute("aria-current", "true");
      open.addEventListener("click", () => { selectSession(session.id).catch(handleActionError); });

      const rename = document.createElement("button");
      rename.type = "button";
      rename.className = "mini-button";
      rename.textContent = "改名";
      rename.setAttribute("aria-label", `重命名会话：${session.title || "新对话"}`);
      rename.addEventListener("click", () => { renameSession(session).catch(handleActionError); });

      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "mini-button";
      remove.textContent = "删除";
      remove.setAttribute("aria-label", `删除会话：${session.title || "新对话"}`);
      remove.addEventListener("click", () => { deleteSession(session).catch(handleActionError); });

      li.append(open, rename, remove);
      list.append(li);
    }
  }

  function handleActionError(err) {
    setStatus(err && err.message ? err.message : "操作失败，请稍后重试。", true);
  }

  async function refreshSessions() {
    state.sessions = await api("/api/sessions");
    renderSessionList();
  }

  async function newSession() {
    if (state.sending || state.uploading) return;
    try {
      const created = await api("/api/sessions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: "{}",
      });
      await refreshSessions();
      await selectSession(created.id);
      $("message-input").focus();
    } catch (err) {
      handleActionError(err);
    }
  }

  async function renameSession(session) {
    if (state.sending) return;
    const value = window.prompt("新的会话标题", session.title || "新对话");
    if (value === null) return;
    const title = value.trim();
    if (!title) {
      setStatus("会话标题不能为空。", true);
      return;
    }
    await api(`/api/sessions/${session.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title }),
    });
    await refreshSessions();
    setStatus("已重命名会话。", false);
  }

  async function deleteSession(session) {
    if (state.sending) return;
    if (!window.confirm(`确定删除会话“${session.title || "新对话"}”吗？相关消息和图片也会删除。`)) return;
    await api(`/api/sessions/${session.id}`, { method: "DELETE" });
    const wasCurrent = session.id === state.currentSessionId;
    await refreshSessions();
    if (wasCurrent) {
      if (state.sessions.length) await selectSession(state.sessions[0].id);
      else await newSession();
    }
    setStatus("已删除会话。", false);
  }

  async function selectSession(sessionId) {
    if (state.sending) {
      setStatus("请等待当前回答完成后再切换会话。", true);
      return;
    }
    stopSpeaking();
    state.currentSessionId = sessionId;
    try { localStorage.setItem(LAST_SESSION_KEY, String(sessionId)); } catch (_err) { /* ignore */ }
    renderSessionList();
    const detail = await api(`/api/sessions/${sessionId}`);
    renderMessages(detail.messages || []);
    const lastAssistant = [...(detail.messages || [])].reverse().find((m) => m.role === "assistant");
    state.lastAssistantText = lastAssistant ? (lastAssistant.content || "") : "";
    setStatus("", false);
    setHint("");
    setBusyControls();
  }

  function renderImagePreview() {
    const box = $("image-preview");
    box.textContent = "";
    if (!state.imagePreviewSrc) {
      box.classList.add("hidden");
      return;
    }
    box.classList.remove("hidden");
    const img = document.createElement("img");
    img.src = state.imagePreviewSrc;
    img.alt = `待发送图片：${state.imageName || "已选择的图片"}`;
    const name = document.createElement("span");
    name.className = "image-name";
    name.textContent = state.imageName || "已选择的图片";
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "mini-button";
    remove.textContent = "移除图片";
    remove.setAttribute("aria-label", "移除待发送图片");
    remove.disabled = state.uploading || state.sending;
    remove.addEventListener("click", () => {
      clearImageSelection();
      setStatus("已移除图片。", false);
    });
    box.append(img, name, remove);
  }

  function clearImageSelection() {
    if (state.imageObjectUrl) {
      URL.revokeObjectURL(state.imageObjectUrl);
    }
    state.imageId = null;
    state.imageUrl = null;
    state.imagePreviewSrc = null;
    state.imageName = null;
    state.imageObjectUrl = null;
    renderImagePreview();
    setBusyControls();
  }

  async function uploadSelectedFile(file) {
    if (!file || state.uploading || state.sending) return;
    if (file.size > 8 * 1024 * 1024) {
      setStatus("图片不能超过 8 MB，请压缩或换一张。", true);
      return;
    }
    clearImageSelection();
    state.uploading = true;
    state.imageName = file.name || "已选择的图片";
    state.imageObjectUrl = URL.createObjectURL(file);
    state.imagePreviewSrc = state.imageObjectUrl;
    setStatus("正在上传图片……", false);
    setBusyControls();
    renderImagePreview();
    try {
      const form = new FormData();
      form.append("file", file, file.name || "image.jpg");
      const result = await api("/api/images", { method: "POST", body: form });
      if (state.imageObjectUrl) URL.revokeObjectURL(state.imageObjectUrl);
      state.imageObjectUrl = null;
      state.imageId = result.id;
      state.imageUrl = result.url;
      state.imagePreviewSrc = result.url;
      state.imageName = result.original_name || state.imageName;
      setStatus("图片已上传，可以发送。", false);
    } catch (err) {
      clearImageSelection();
      setStatus(err.message || "图片上传失败。", true);
    } finally {
      state.uploading = false;
      setBusyControls();
      renderImagePreview();
    }
  }

  function stopSpeaking() {
    if (!ttsSupported) return;
    try { window.speechSynthesis.cancel(); } catch (_err) { /* ignore */ }
    state.currentUtterance = null;
    state.speaking = false;
    updateSpeechUI();
  }

  function chooseChineseVoice() {
    if (!voices.length && ttsSupported) voices = window.speechSynthesis.getVoices();
    return voices.find((voice) => /^zh(-|_)/i.test(voice.lang || "")) || null;
  }

  function speak(text) {
    const value = (text || "").trim();
    if (!value) return;
    if (!ttsSupported) {
      setStatus("当前浏览器不支持语音朗读，请阅读文本。", true);
      return;
    }
    stopSpeaking();
    try {
      const utterance = new SpeechSynthesisUtterance(value);
      utterance.lang = "zh-CN";
      utterance.rate = state.rate;
      const voice = chooseChineseVoice();
      if (voice) utterance.voice = voice;
      utterance.onstart = () => {
        if (state.currentUtterance === utterance) {
          state.speaking = true;
          updateSpeechUI();
        }
      };
      utterance.onend = () => {
        if (state.currentUtterance === utterance) {
          state.currentUtterance = null;
          state.speaking = false;
          updateSpeechUI();
        }
      };
      utterance.onerror = (event) => {
        if (state.currentUtterance === utterance) {
          state.currentUtterance = null;
          state.speaking = false;
          updateSpeechUI();
        }
        if (event.error !== "canceled" && event.error !== "interrupted") {
          setStatus("朗读失败，请阅读文本。", true);
        }
      };
      state.currentUtterance = utterance;
      state.speaking = true;
      updateSpeechUI();
      window.speechSynthesis.speak(utterance);
    } catch (_err) {
      state.currentUtterance = null;
      state.speaking = false;
      updateSpeechUI();
      setStatus("朗读失败，请阅读文本。", true);
    }
  }

  function startRecognition() {
    if (!SpeechRecognitionCtor) {
      setHint("当前浏览器不支持语音识别，请使用文字输入（推荐 Chrome/Edge）。");
      return;
    }
    if (state.sending || state.uploading) return;
    if (state.recognizing && state.recognition) {
      state.recognition.stop();
      return;
    }
    stopSpeaking();
    const recognition = new SpeechRecognitionCtor();
    recognition.lang = "zh-CN";
    recognition.interimResults = true;
    recognition.continuous = false;
    recognition.maxAlternatives = 1;
    state.recognition = recognition;
    state.recognizing = true;
    state.voiceBase = $("message-input").value.trim();
    state.voiceUsed = false;
    state.errorShown = false;
    setHint("正在听……请说话，然后再点一次按钮结束。");
    updateSpeechUI();
    $("voice-btn").textContent = "结束语音";
    $("voice-btn").setAttribute("aria-pressed", "true");

    recognition.onresult = (event) => {
      let transcript = "";
      for (let i = 0; i < event.results.length; i += 1) {
        transcript += event.results[i][0].transcript || "";
      }
      const combined = `${state.voiceBase} ${transcript}`.trim();
      $("message-input").value = combined;
      state.voiceUsed = Boolean(combined);
      setHint("已识别语音，可编辑后点击发送。");
    };
    recognition.onerror = (event) => {
      state.errorShown = true;
      setHint(SPEECH_ERRORS[event.error] || "语音识别失败，请重试或使用文字输入。");
    };
    recognition.onend = () => {
      state.recognizing = false;
      state.recognition = null;
      updateSpeechUI();
      $("voice-btn").textContent = "语音提问";
      $("voice-btn").setAttribute("aria-pressed", "false");
      if (!state.errorShown && !state.voiceUsed) {
        setHint("没有识别到语音，请重试或使用文字输入。");
      }
    };
    try {
      recognition.start();
    } catch (_err) {
      state.recognizing = false;
      state.recognition = null;
      updateSpeechUI();
      setHint("语音识别无法启动，请改用文字输入。");
    }
  }

  function appendUserMessage(text, imageUrl) {
    const empty = $("chat-log").querySelector(".empty-state");
    if (empty) empty.remove();
    const node = createMessageElement({
      role: "user",
      content: text,
      image_url: imageUrl || null,
      created_at: new Date().toISOString(),
    });
    $("chat-log").append(node);
    scrollToBottom();
    return node;
  }

  function appendAssistantPlaceholder() {
    const node = createMessageElement({
      role: "assistant",
      content: "",
      created_at: new Date().toISOString(),
    });
    node.classList.add("streaming");
    $("chat-log").append(node);
    scrollToBottom();
    return node;
  }

  function markAssistantError(node, textEl, message, partial, controller) {
    textEl.textContent = `${partial ? partial + "\n\n" : ""}⚠ ${message}`;
    textEl.classList.add("error-text");
    node.classList.remove("streaming");
    setStatus("出错了：" + message, true);
    if (state.abortController !== controller) return;
    state.sending = false;
    state.abortController = null;
    setBusyControls();
  }

  function parseSseFrame(frame) {
    let event = "message";
    const dataLines = [];
    for (const line of frame.split("\n")) {
      if (!line || line.startsWith(":")) continue;
      const idx = line.indexOf(":");
      const field = idx === -1 ? line : line.slice(0, idx);
      let value = idx === -1 ? "" : line.slice(idx + 1);
      if (value.startsWith(" ")) value = value.slice(1);
      if (field === "event") event = value;
      else if (field === "data") dataLines.push(value);
    }
    if (!dataLines.length) return null;
    try {
      return { event, data: JSON.parse(dataLines.join("\n")) };
    } catch (_err) {
      return null;
    }
  }

  async function sendMessage() {
    if (state.sending || state.uploading) return;
    if (state.recognizing) {
      setHint("请先点击“结束语音”，确认识别文本后再发送。");
      return;
    }
    if (!state.currentSessionId) {
      await newSession();
      if (!state.currentSessionId) return;
    }
    let text = $("message-input").value.trim();
    if (!text) {
      if (state.imageId) text = "请描述这张图片。";
      else {
        setStatus("请先输入问题，或点击“语音提问”。", true);
        $("message-input").focus();
        return;
      }
    }
    if (text.length > 2000) {
      setStatus("消息超过 2000 字，请缩短后再发送。", true);
      return;
    }

    const imageId = state.imageId;
    const imageUrl = state.imageUrl;
    const inputMode = state.voiceUsed ? "voice" : "text";
    const sessionId = state.currentSessionId;

    stopSpeaking();
    state.sending = true;
    const controller = new AbortController();
    state.abortController = controller;
    $("message-input").value = "";
    state.voiceUsed = false;
    state.voiceBase = "";
    clearImageSelection();
    const userNode = appendUserMessage(text, imageUrl);
    const assistantNode = appendAssistantPlaceholder();
    const textEl = assistantNode.querySelector(".message-text");
    const ctx = {
      assistantText: "",
      trace: [],
      finished: false,
      failed: false,
      node: assistantNode,
      textEl,
    };
    setBusyControls();
    setStatus("正在思考……", false);
    scrollToBottom();

    try {
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json", "Accept": "text/event-stream" },
        body: JSON.stringify({
          session_id: sessionId,
          text,
          image_id: imageId,
          input_mode: inputMode,
        }),
        signal: controller.signal,
      });

      if (!response.ok) {
        let message = "发送失败，请稍后重试。";
        try {
          const payload = await response.json();
          if (payload && payload.detail) {
            message = typeof payload.detail === "string" ? payload.detail : payload.detail.message || message;
          }
        } catch (_err) { /* keep generic */ }
        throw new Error(message);
      }
      if (!response.body) throw new Error("浏览器不支持流式响应，请使用较新的 Chrome/Edge。");

      const reader = response.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";
      let sawDone = false;

      const handleEvent = (event, data) => {
        if (event === "status") {
          if (data.stage === "thinking") setStatus("正在思考……", false);
          else if (data.stage === "tool") setStatus("正在查询……", false);
          else if (data.stage === "generating") setStatus("正在生成回答……", false);
        } else if (event === "tool_call") {
          const label = TOOL_LABELS[data.name] || data.name || "工具";
          setStatus(`正在查询${label}……`, false);
        } else if (event === "tool_result") {
          const label = TOOL_LABELS[data.name] || data.name || "工具";
          const summary = data.summary || (data.ok ? "完成" : "失败");
          ctx.trace.push({ name: data.name, ok: data.ok, summary });
          setStatus(data.ok ? `${label}查询完成：${summary}` : `${label}查询失败：${summary}`, !data.ok);
        } else if (event === "delta") {
          ctx.assistantText += data.text || "";
          ctx.textEl.textContent = ctx.assistantText;
          scrollToBottom();
        } else if (event === "done") {
          sawDone = true;
          ctx.finished = true;
          ctx.node.classList.remove("streaming");
          appendTrace(ctx.node, ctx.trace);
          const finalText = ctx.assistantText.trim();
          state.lastAssistantText = finalText;
          if (finalText && state.autoRead) speak(finalText);
          setStatus(finalText ? "回答完成。" : "回答为空，请重试。", !finalText);
          if (state.abortController === controller) {
            state.sending = false;
            state.abortController = null;
            setBusyControls();
          }
          refreshSessions().catch(() => {});
        } else if (event === "error") {
          ctx.failed = true;
          ctx.finished = true;
          markAssistantError(ctx.node, ctx.textEl, data.message || "处理失败，请稍后重试。", ctx.assistantText, controller);
        }
      };

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        buffer = buffer.replace(/\r\n/g, "\n");
        let separator;
        while ((separator = buffer.indexOf("\n\n")) !== -1) {
          const frame = buffer.slice(0, separator);
          buffer = buffer.slice(separator + 2);
          const parsed = parseSseFrame(frame);
          if (parsed) handleEvent(parsed.event, parsed.data);
        }
      }

      if (!sawDone && !ctx.failed) {
        markAssistantError(ctx.node, ctx.textEl, "连接提前结束，回答可能不完整，请重试。", ctx.assistantText, controller);
      }
    } catch (err) {
      if (err && err.name === "AbortError") {
        if (state.abortController === controller) {
          state.sending = false;
          state.abortController = null;
          setBusyControls();
        }
        return;
      }
      const message = err && err.message ? err.message : "发送失败，请稍后重试。";
      markAssistantError(ctx.node, ctx.textEl, message, ctx.assistantText, controller);
    } finally {
      if (state.abortController === controller) {
        state.sending = false;
        state.abortController = null;
        setBusyControls();
      }
      if (userNode && state.currentSessionId === sessionId) {
        // Keep the user message visible even if the network failed.
      }
    }
  }

  function bindEvents() {
    $("composer").addEventListener("submit", (event) => {
      event.preventDefault();
      sendMessage();
    });
    $("message-input").addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        sendMessage();
      }
    });
    $("new-session-btn").addEventListener("click", () => { newSession(); });
    $("clear-input-btn").addEventListener("click", () => {
      if (state.sending) return;
      $("message-input").value = "";
      state.voiceUsed = false;
      setHint("");
      $("message-input").focus();
    });
    $("auto-read-toggle").addEventListener("change", (event) => {
      state.autoRead = event.target.checked;
      saveSettings();
    });
    $("rate-slider").addEventListener("input", (event) => {
      state.rate = Math.min(1.5, Math.max(0.8, Number(event.target.value)));
      $("rate-value").textContent = state.rate.toFixed(1);
      saveSettings();
    });
    $("stop-btn").addEventListener("click", () => { stopSpeaking(); });
    $("replay-btn").addEventListener("click", () => {
      if (state.lastAssistantText) speak(state.lastAssistantText);
      else setStatus("暂时没有可以朗读的回答。", false);
    });
    $("contrast-toggle").addEventListener("click", () => {
      state.highContrast = !state.highContrast;
      applySettings();
      saveSettings();
    });
    $("large-text-toggle").addEventListener("click", () => {
      state.largeText = !state.largeText;
      applySettings();
      saveSettings();
    });
    $("voice-btn").addEventListener("click", startRecognition);
    const handleFile = (event) => {
      const file = event.target.files && event.target.files[0];
      event.target.value = "";
      if (file) uploadSelectedFile(file);
    };
    $("camera-input").addEventListener("change", handleFile);
    $("file-input").addEventListener("change", handleFile);
    $("camera-btn").addEventListener("click", () => { if (!state.sending && !state.uploading) $("camera-input").click(); });
    $("choose-image-btn").addEventListener("click", () => { if (!state.sending && !state.uploading) $("file-input").click(); });

    if (ttsSupported) {
      window.speechSynthesis.onvoiceschanged = () => { voices = window.speechSynthesis.getVoices(); };
      voices = window.speechSynthesis.getVoices();
    }
    window.addEventListener("beforeunload", () => {
      if (ttsSupported) window.speechSynthesis.cancel();
    });
  }

  async function bootstrap() {
    if (!SpeechRecognitionCtor) {
      setHint("当前浏览器不支持语音识别，请用文字输入（推荐 Chrome/Edge）。");
    }
    if (!ttsSupported) {
      setHint((($("voice-hint").textContent || "") + " 当前浏览器不支持朗读。").trim());
    }
    try {
      await refreshSessions();
      let saved = null;
      try { saved = Number(localStorage.getItem(LAST_SESSION_KEY)); } catch (_err) { /* ignore */ }
      if (!state.sessions.length) {
        await newSession();
      } else {
        const target = state.sessions.find((s) => s.id === saved) || state.sessions[0];
        await selectSession(target.id);
      }
    } catch (err) {
      handleActionError(err);
    }
    setBusyControls();
  }

  function init() {
    loadSettings();
    applySettings();
    bindEvents();
    updateSpeechUI();
    renderImagePreview();
    bootstrap();
  }

  init();
})();
