const fileInput = document.getElementById("file-input");
const uploadLabel = document.getElementById("upload-label");
const documentName = document.getElementById("document-name");
const documentMeta = document.getElementById("document-meta");
const removeDocumentButton = document.getElementById("remove-document");
const questionInput = document.getElementById("question-input");
const sendButton = document.getElementById("send-button");
const chatForm = document.getElementById("chat-form");
const welcome = document.getElementById("welcome");
const messages = document.getElementById("messages");
const modelName = document.getElementById("model-name");
const modelStatus = document.getElementById("model-status");
const toast = document.getElementById("toast");
const history = [];
let busy = false;
let toastTimer;

async function api(path, body) {
  const response = await fetch(path, {
    method: body === undefined ? "GET" : "POST",
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  let result;
  try {
    result = await response.json();
  } catch {
    throw new Error("The app returned an unreadable response.");
  }
  if (!response.ok) throw new Error(result.error || "Something went wrong.");
  return result;
}

function showToast(message) {
  toast.textContent = message;
  toast.classList.add("visible");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove("visible"), 3600);
}

function setDocument(name, chunks, characters) {
  documentName.textContent = name || "No document yet";
  documentMeta.textContent = name
    ? `${chunks} passages · ${characters.toLocaleString()} characters`
    : "Add one to get started";
  removeDocumentButton.classList.toggle("hidden", !name);
  questionInput.disabled = !name;
  sendButton.disabled = !name || busy;
  questionInput.placeholder = name
    ? "Ask anything about your document…"
    : "Upload a document to start asking…";
  document.getElementById("document-card").classList.toggle("has-document", Boolean(name));
}

function setModelStatus(ollamaRunning, modelAvailable) {
  modelStatus.classList.toggle("offline", !ollamaRunning || !modelAvailable);
  const label = !ollamaRunning
    ? "Ollama not connected"
    : modelAvailable
      ? "Ready on this device"
      : "Model not installed";
  modelStatus.innerHTML = `<span class="status-dot"></span> ${label}`;
}

function appendMessage(role, text, typing = false) {
  welcome.classList.add("hidden");
  messages.classList.remove("hidden");
  const message = document.createElement("div");
  message.className = `message ${role}`;
  if (role === "assistant") {
    const avatar = document.createElement("div");
    avatar.className = "message-avatar";
    avatar.textContent = "p";
    message.append(avatar);
  }
  const body = document.createElement("div");
  body.className = "message-body";
  if (typing) {
    body.innerHTML = '<div class="typing-indicator" aria-label="Thinking"><span></span><span></span><span></span></div>';
  } else if (role === "assistant") {
    renderAnswer(body, text);
  } else {
    body.textContent = text;
  }
  message.append(body);
  messages.append(message);
  document.getElementById("conversation").scrollTop = document.getElementById("conversation").scrollHeight;
  return message;
}

function renderAnswer(container, text) {
  const safeText = text.replace(/\r/g, "").trim();
  const blocks = safeText.split(/\n{2,}/);
  for (const block of blocks) {
    const lines = block.split("\n");
    if (lines.every((line) => /^\s*[-*]\s+/.test(line))) {
      const list = document.createElement("ul");
      for (const line of lines) {
        const item = document.createElement("li");
        appendInline(item, line.replace(/^\s*[-*]\s+/, ""));
        list.append(item);
      }
      container.append(list);
    } else {
      const paragraph = document.createElement("p");
      appendInline(paragraph, block);
      container.append(paragraph);
    }
  }
}

function appendInline(parent, text) {
  const pattern = /(\[Page \d+\]|\[Excerpt \d+\]|\*\*[^*]+\*\*)/g;
  let position = 0;
  for (const match of text.matchAll(pattern)) {
    parent.append(document.createTextNode(text.slice(position, match.index)));
    const node = document.createElement(match[0].startsWith("**") ? "strong" : "span");
    if (node.tagName === "SPAN") node.className = "message-citation";
    node.textContent = match[0].startsWith("**") ? match[0].slice(2, -2) : match[0];
    parent.append(node);
    position = match.index + match[0].length;
  }
  parent.append(document.createTextNode(text.slice(position)));
}

async function uploadFile(file) {
  if (file.size > 15 * 1024 * 1024) {
    showToast("That file is over the 15 MB limit.");
    fileInput.value = "";
    return;
  }
  const originalLabel = uploadLabel.textContent;
  uploadLabel.textContent = "Reading…";
  try {
    const data = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result).split(",")[1]);
      reader.onerror = () => reject(new Error("This file couldn't be read."));
      reader.readAsDataURL(file);
    });
    const result = await api("/api/upload", { name: file.name, data });
    setDocument(result.name, result.chunks, result.characters);
    messages.replaceChildren();
    messages.classList.add("hidden");
    welcome.classList.remove("hidden");
    history.length = 0;
    showToast("Document ready. Ask away!");
    questionInput.focus();
  } catch (error) {
    setDocument(null, 0, 0);
    showToast(error.message);
  } finally {
    uploadLabel.textContent = originalLabel;
    fileInput.value = "";
  }
}

async function sendQuestion(text) {
  if (!text.trim() || busy || questionInput.disabled) return;
  const question = text.trim();
  appendMessage("user", question);
  const previousHistory = history.slice();
  history.push({ role: "user", content: question });
  questionInput.value = "";
  resizeInput();
  busy = true;
  sendButton.disabled = true;
  const pending = appendMessage("assistant", "", true);
  try {
    const result = await api("/api/chat", { question, history: previousHistory });
    pending.remove();
    appendMessage("assistant", result.answer);
    history.push({ role: "assistant", content: result.answer });
  } catch (error) {
    pending.remove();
    appendMessage("assistant", error.message);
    history.pop();
  } finally {
    busy = false;
    sendButton.disabled = questionInput.disabled;
    questionInput.focus();
  }
}

function resizeInput() {
  questionInput.style.height = "auto";
  questionInput.style.height = `${Math.min(questionInput.scrollHeight, 120)}px`;
}

fileInput.addEventListener("change", () => {
  const file = fileInput.files && fileInput.files[0];
  if (file) uploadFile(file);
});

document.getElementById("remove-document").addEventListener("click", async () => {
  try {
    await api("/api/clear", {});
    setDocument(null, 0, 0);
    history.length = 0;
    messages.replaceChildren();
    messages.classList.add("hidden");
    welcome.classList.remove("hidden");
    showToast("Document removed.");
  } catch (error) {
    showToast(error.message);
  }
});

chatForm.addEventListener("submit", (event) => {
  event.preventDefault();
  sendQuestion(questionInput.value);
});

questionInput.addEventListener("input", resizeInput);
questionInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    chatForm.requestSubmit();
  }
});

document.querySelectorAll(".suggestion").forEach((button) => {
  button.addEventListener("click", () => {
    if (questionInput.disabled) {
      showToast("Add a document first, then try a question.");
      return;
    }
    sendQuestion(button.dataset.question);
  });
});

document.getElementById("new-chat").addEventListener("click", () => {
  history.length = 0;
  messages.replaceChildren();
  messages.classList.add("hidden");
  welcome.classList.remove("hidden");
  questionInput.focus();
});

async function initialize() {
  try {
    const status = await api("/api/status");
    modelName.textContent = status.model;
    if (status.document) setDocument(status.document, 0, 0);
    setModelStatus(status.ollamaRunning, status.modelAvailable);
  } catch {
    setModelStatus(false, false);
  }
}

initialize();
