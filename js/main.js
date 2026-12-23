import { renderRichContent } from "./markdown.js";

const fileInput = document.getElementById("file-input");
const dropZone = document.getElementById("drop-zone");
const uploadStatus = document.getElementById("upload-status");
const docCount = document.getElementById("doc-count");
const docList = document.getElementById("doc-list");
const clearDocsBtn = document.getElementById("clear-docs-btn");
const clearChatBtn = document.getElementById("clear-chat-btn");
const statusPill = document.getElementById("status-pill");
const messagesEl = document.getElementById("messages");
const errorBanner = document.getElementById("error-banner");
const chatForm = document.getElementById("chat-form");
const questionInput = document.getElementById("question-input");
const sendBtn = document.getElementById("send-btn");

let activeController = null;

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
  questionInput.disabled = busy;
  sendBtn.classList.toggle("stop-mode", busy);
  sendBtn.textContent = busy ? "Stop" : "Ask";
  statusPill.classList.toggle("is-busy", busy);
  statusPill.textContent = busy ? "Retrieving & Answering..." : "Ready";
}

function renderDocuments(documents) {
  docCount.textContent = String(documents.length);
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
  fileInput.value = "";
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

function attachCopyButton(wrapper, getText, bubble) {
  const actions = document.createElement("div");
  actions.className = "msg-actions";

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

  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      signal: activeController.signal,
      body: JSON.stringify({ question: trimmed }),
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
          attachSources(wrapper, payload.sources);
        }
        if (payload.token) {
          fullReply += payload.token;
          bubble.classList.add("rich-content");
          bubble.innerHTML = renderRichContent(fullReply);
          messagesEl.scrollTop = messagesEl.scrollHeight;
        }
      }
    }

    if (!fullReply) {
      bubble.classList.remove("rich-content");
      bubble.textContent = "No response received.";
    } else {
      attachCopyButton(wrapper, () => fullReply, bubble);
    }
  } catch (err) {
    if (err.name === "AbortError") {
      if (fullReply) {
        bubble.classList.add("rich-content");
        bubble.innerHTML = renderRichContent(fullReply);
        attachCopyButton(wrapper, () => fullReply, bubble);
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
