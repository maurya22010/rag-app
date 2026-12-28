import { renderRichContent } from "./markdown.js";

const fileInput = document.getElementById("file-input");
const dropZone = document.getElementById("drop-zone");
const uploadStatus = document.getElementById("upload-status");
const docCount = document.getElementById("doc-count");
const docList = document.getElementById("doc-list");
const clearDocsBtn = document.getElementById("clear-docs-btn");
const clearChatBtn = document.getElementById("clear-chat-btn");
const thinkingToggle = document.getElementById("thinking-toggle");
const statusPill = document.getElementById("status-pill");
const messagesEl = document.getElementById("messages");
const errorBanner = document.getElementById("error-banner");
const chatForm = document.getElementById("chat-form");
const questionInput = document.getElementById("question-input");
const sendBtn = document.getElementById("send-btn");

let activeController = null;
let isUploading = false;
let currentDocCount = 0;

function setUploadStatus(msg, isError = false) {
  if (!msg) {
    uploadStatus.hidden = true;
    uploadStatus.textContent = "";
    return;
  }
  uploadStatus.textContent = msg;
  uploadStatus.classList.toggle("is-error", isError);
  uploadStatus.hidden = false;
}

function showError(msg) {
  errorBanner.textContent = msg;
  errorBanner.hidden = !msg;
}

function setBusy(busy) {
  questionInput.disabled = busy || isUploading;
  sendBtn.disabled = isUploading && !busy;
  if (thinkingToggle) {
    thinkingToggle.disabled = busy;
  }
  sendBtn.classList.toggle("stop-mode", busy);
  sendBtn.textContent = busy ? "Stop" : "Ask";
  statusPill.classList.toggle("is-busy", busy || isUploading);
  if (isUploading) {
    statusPill.textContent = "Indexing Document...";
  } else {
    statusPill.textContent = busy ? "Retrieving & Answering..." : "Ready";
  }
}

function renderDocuments(documents) {
  currentDocCount = documents.length;
  docCount.textContent = String(currentDocCount);
  docList.innerHTML = "";
  if (!documents.length) {
    const empty = document.createElement("li");
    empty.className = "doc-empty";
    empty.textContent = "No documents uploaded yet.";
    docList.appendChild(empty);
    return;
  }

  for (const doc of documents) {
    const li = document.createElement("li");
    li.className = "doc-item";

    const meta = document.createElement("div");
    meta.className = "doc-meta";

    const name = document.createElement("div");
    name.className = "doc-name";
    name.textContent = doc.name;
    name.title = doc.name;

    const chunks = document.createElement("div");
    chunks.className = "doc-chunks";
    chunks.textContent = `${doc.chunks} ${doc.chunks === 1 ? "chunk" : "chunks"}`;

    meta.append(name, chunks);

    const removeBtn = document.createElement("button");
    removeBtn.type = "button";
    removeBtn.className = "doc-remove-btn";
    removeBtn.textContent = "×";
    removeBtn.title = `Remove ${doc.name}`;
    removeBtn.addEventListener("click", () => removeDocument(doc.name));

    li.append(meta, removeBtn);
    docList.appendChild(li);
  }
}

async function refreshDocuments() {
  try {
    const res = await fetch("/api/docs");
    const data = await res.json();
    renderDocuments(data.documents || []);
  } catch {
    renderDocuments([]);
  }
}

async function removeDocument(name) {
  const res = await fetch(`/api/docs?name=${encodeURIComponent(name)}`, { method: "DELETE" });
  const data = await res.json();
  renderDocuments(data.documents || []);
}

function arrayBufferToBase64(buffer) {
  const bytes = new Uint8Array(buffer);
  let binary = "";
  const chunkSize = 0x8000;
  for (let i = 0; i < bytes.length; i += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunkSize));
  }
  return btoa(binary);
}

async function uploadFiles(files) {
  if (!files || !files.length) {
    return;
  }
  showError("");
  isUploading = true;
  setBusy(Boolean(activeController));
  try {
    for (const file of files) {
      setUploadStatus(`Indexing ${file.name}...`);
      try {
        const buffer = await file.arrayBuffer();
        const contentBase64 = arrayBufferToBase64(buffer);
        const res = await fetch("/api/upload", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ filename: file.name, contentBase64 }),
        });
        const data = await res.json();
        if (!res.ok) {
          setUploadStatus(data.error || `Failed to upload ${file.name}`, true);
          continue;
        }
        renderDocuments(data.documents || []);
        setUploadStatus(`Indexed ${data.uploaded.name} (${data.uploaded.chunks} chunks)`);
      } catch {
        setUploadStatus(`Error uploading ${file.name}`, true);
      }
    }
  } finally {
    isUploading = false;
    setBusy(Boolean(activeController));
    fileInput.value = "";
  }
}

function formatPlainTextForCopy(rawText) {
  return rawText
    .replaceAll("&nbsp;", " ")
    .split("\n")
    .map((line) => {
      const trimmed = line.trim();
      if (trimmed.startsWith("|") && trimmed.endsWith("|")) {
        return line.replace(/<br\s*\/?>/gi, "; ");
      }
      return line.replace(/<br\s*\/?>/gi, "\n");
    })
    .join("\n");
}

async function copyMessageContent(rawText, bubble) {
  const plainText = formatPlainTextForCopy(rawText);
  if (bubble && typeof ClipboardItem !== "undefined" && navigator.clipboard.write) {
    const clone = bubble.cloneNode(true);
    clone.querySelectorAll(".code-copy-btn").forEach((btn) => btn.remove());
    const htmlBlob = new Blob([clone.innerHTML], { type: "text/html" });
    const textBlob = new Blob([plainText], { type: "text/plain" });
    try {
      await navigator.clipboard.write([
        new ClipboardItem({ "text/html": htmlBlob, "text/plain": textBlob }),
      ]);
      return;
    } catch {
      // Fall back to plain text clipboard write
    }
  }
  await navigator.clipboard.writeText(plainText);
}

function verifyGroundedResponse(answerText, sources) {
  const text = (answerText || "").trim();
  if (!text) {
    return null;
  }
  const lower = text.toLowerCase();
  const admittedMissing =
    lower.includes("do not contain") ||
    lower.includes("does not contain") ||
    lower.includes("not mentioned") ||
    lower.includes("not present in") ||
    lower.includes("don't have");
  if (admittedMissing) {
    return { ok: true, label: "Grounded (Honest gap)" };
  }
  const citedSource = (sources || []).some((src) => lower.includes((src.doc || "").toLowerCase()));
  if (citedSource || /chunk\s*#?\d+/i.test(text)) {
    return { ok: true, label: "Grounded (Cited)" };
  }
  return { ok: false, label: "Uncited — verify sources" };
}

function attachCopyButton(wrapper, getText, bubble, grade = null, cacheHit = false) {
  const actions = document.createElement("div");
  actions.className = "msg-actions";

  if (cacheHit) {
    const cacheBadge = document.createElement("span");
    cacheBadge.className = "cache-badge";
    cacheBadge.textContent = "Cached";
    cacheBadge.title = "Served from prompt cache";
    actions.appendChild(cacheBadge);
  }

  if (grade) {
    const badge = document.createElement("span");
    badge.className = `grade-badge ${grade.ok ? "is-pass" : "is-warn"}`;
    badge.textContent = `${grade.ok ? "✓" : "⚠"} ${grade.label}`;
    actions.appendChild(badge);
  }

  const copyBtn = document.createElement("button");
  copyBtn.type = "button";
  copyBtn.className = "copy-btn";
  copyBtn.textContent = "Copy";
  copyBtn.addEventListener("click", async () => {
    try {
      await copyMessageContent(getText(), bubble);
      copyBtn.textContent = "Copied!";
      setTimeout(() => {
        copyBtn.textContent = "Copy";
      }, 1500);
    } catch {
      copyBtn.textContent = "Failed";
    }
  });

  actions.appendChild(copyBtn);
  wrapper.appendChild(actions);
}

function splitThinkingAndAnswer(rawText) {
  const closed = rawText.match(/<thinking>([\s\S]*?)<\/thinking>/i);
  if (closed) {
    const thinking = closed[1].trim();
    const answer = rawText.replace(closed[0], "").trim();
    return { thinking, answer, isStreamingThinking: false };
  }
  const openIdx = rawText.toLowerCase().indexOf("<thinking>");
  if (openIdx !== -1) {
    const thinking = rawText.slice(openIdx + 10).trim();
    const answer = rawText.slice(0, openIdx).trim();
    return { thinking, answer, isStreamingThinking: true };
  }
  return { thinking: "", answer: rawText, isStreamingThinking: false };
}

function renderAssistantBubble(bubble, rawText) {
  const { thinking, answer, isStreamingThinking } = splitThinkingAndAnswer(rawText);
  bubble.innerHTML = "";
  if (thinking) {
    const details = document.createElement("details");
    details.className = "thinking-box";
    if (isStreamingThinking) {
      details.open = true;
    }
    const summary = document.createElement("summary");
    summary.textContent = isStreamingThinking ? "Thinking..." : "Thinking Process";
    const body = document.createElement("div");
    body.className = "thinking-body";
    body.textContent = thinking;
    details.append(summary, body);
    bubble.appendChild(details);
  }
  if (answer) {
    const answerDiv = document.createElement("div");
    answerDiv.innerHTML = renderRichContent(answer);
    bubble.appendChild(answerDiv);
  } else if (isStreamingThinking) {
    const hint = document.createElement("div");
    hint.textContent = "Formulating final answer...";
    bubble.appendChild(hint);
  }
}

function appendMessage(role, text, isRich = true) {
  const wrapper = document.createElement("div");
  wrapper.className = `message ${role}`;

  const bubble = document.createElement("div");
  bubble.className = "bubble";
  if (isRich) {
    bubble.classList.add("rich-content");
    bubble.innerHTML = renderRichContent(text);
  } else {
    bubble.textContent = text;
  }
  wrapper.appendChild(bubble);

  messagesEl.appendChild(wrapper);
  messagesEl.scrollTop = messagesEl.scrollHeight;
  return { wrapper, bubble };
}

function attachSources(wrapper, sources) {
  if (!sources || !sources.length) {
    return;
  }
  const row = document.createElement("div");
  row.className = "sources-row";
  for (const src of sources) {
    const tag = document.createElement("span");
    tag.className = "source-tag";
    tag.textContent = `${src.doc} #${src.chunk}`;
    row.appendChild(tag);
  }
  wrapper.appendChild(row);
}

async function askQuestion(question) {
  if (isUploading) {
    showError("Please wait until document indexing finishes.");
    return;
  }
  if (currentDocCount === 0) {
    showError("Please upload at least one document first.");
    return;
  }
  const trimmed = question.trim();
  if (!trimmed) {
    showError("Please enter a question.");
    return;
  }
  showError("");
  appendMessage("user", trimmed);
  questionInput.value = "";
  questionInput.style.height = "auto";
  setBusy(true);

  const { wrapper, bubble } = appendMessage("assistant", "Searching documents...", false);
  activeController = new AbortController();
  let fullReply = "";
  let retrievedSources = [];
  let cacheHit = false;

  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      signal: activeController.signal,
      body: JSON.stringify({
        question: trimmed,
        thinking: Boolean(thinkingToggle && thinkingToggle.checked),
      }),
    });

    if (!res.ok) {
      const errData = await res.json();
      throw new Error(errData.error || "Request failed");
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { value, done } = await reader.read();
      if (done) {
        break;
      }
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop() || "";

      for (const raw of lines) {
        const line = raw.trim();
        if (!line.startsWith("data:")) {
          continue;
        }
        const payload = JSON.parse(line.slice(5).trim());
        if (payload.error) {
          throw new Error(payload.error);
        }
        if (payload.sources) {
          retrievedSources = payload.sources;
          attachSources(wrapper, payload.sources);
        }
        if (payload.cache_hit) {
          cacheHit = true;
        }
        if (payload.token) {
          fullReply += payload.token;
          bubble.classList.add("rich-content");
          renderAssistantBubble(bubble, fullReply);
          messagesEl.scrollTop = messagesEl.scrollHeight;
        }
      }
    }

    if (!fullReply) {
      bubble.classList.remove("rich-content");
      bubble.textContent = "No response received.";
    } else {
      const answerOnly = splitThinkingAndAnswer(fullReply).answer || fullReply;
      const grade = verifyGroundedResponse(answerOnly, retrievedSources);
      attachCopyButton(wrapper, () => answerOnly, bubble, grade, cacheHit);
    }
  } catch (err) {
    if (err.name === "AbortError") {
      if (fullReply) {
        bubble.classList.add("rich-content");
        renderAssistantBubble(bubble, fullReply);
        const answerOnly = splitThinkingAndAnswer(fullReply).answer || fullReply;
        const grade = verifyGroundedResponse(answerOnly, retrievedSources);
        attachCopyButton(wrapper, () => answerOnly, bubble, grade, cacheHit);
      } else {
        bubble.classList.remove("rich-content");
        bubble.textContent = "Generation stopped.";
      }
    } else {
      wrapper.classList.add("error");
      bubble.classList.remove("rich-content");
      bubble.textContent = err.message;
    }
  } finally {
    activeController = null;
    setBusy(false);
    questionInput.focus();
  }
}

fileInput.addEventListener("change", () => uploadFiles(fileInput.files));

dropZone.addEventListener("dragover", (e) => {
  e.preventDefault();
  dropZone.classList.add("drag-over");
});

dropZone.addEventListener("dragleave", () => dropZone.classList.remove("drag-over"));

dropZone.addEventListener("drop", (e) => {
  e.preventDefault();
  dropZone.classList.remove("drag-over");
  uploadFiles(e.dataTransfer.files);
});

clearDocsBtn.addEventListener("click", async () => {
  const res = await fetch("/api/docs", { method: "DELETE" });
  const data = await res.json();
  renderDocuments(data.documents || []);
  setUploadStatus("Knowledge base cleared.");
});

clearChatBtn.addEventListener("click", () => {
  if (activeController) {
    activeController.abort();
  }
  messagesEl.innerHTML = "";
  appendMessage("assistant", "Chat cleared. Ask a question about your uploaded documents.");
});

chatForm.addEventListener("submit", (e) => {
  e.preventDefault();
  if (activeController) {
    activeController.abort();
    return;
  }
  askQuestion(questionInput.value);
});

questionInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    askQuestion(questionInput.value);
  }
});

questionInput.addEventListener("input", () => {
  showError("");
  questionInput.style.height = "auto";
  questionInput.style.height = `${Math.min(questionInput.scrollHeight, 120)}px`;
});

messagesEl.addEventListener("click", async (e) => {
  const btn = e.target.closest(".code-copy-btn");
  if (!btn) {
    return;
  }
  const codeEl = btn.closest(".code-block")?.querySelector("code");
  if (!codeEl) {
    return;
  }
  try {
    await navigator.clipboard.writeText(codeEl.textContent || "");
    btn.textContent = "Copied!";
    setTimeout(() => {
      btn.textContent = "Copy";
    }, 1500);
  } catch {
    btn.textContent = "Failed";
  }
});

refreshDocuments();
