import io
import json
import os
import re
import threading
import urllib.error
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse
from xml.etree import ElementTree

from pypdf import PdfReader


ROOT = Path(__file__).resolve().parent
HOST = "127.0.0.1"
PORT = int(os.environ.get("PORT", "8000"))
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2")
MAX_UPLOAD_BYTES = 15 * 1024 * 1024
MAX_CHAT_BYTES = 64 * 1024
MAX_CHUNK_CHARS = 1100
CHUNK_OVERLAP = 160
STOP_WORDS = {
    "about", "after", "again", "all", "also", "am", "and", "any", "are", "as",
    "at", "be", "because",
    "been", "before", "being", "between", "but", "can", "could", "did", "does",
    "do", "for", "from", "get", "give", "has", "have", "her", "here", "him", "his",
    "how", "if", "in", "into", "is", "it", "its", "just", "let", "like", "make", "many", "more", "most",
    "much", "not", "our", "out", "please", "some", "tell", "than", "that", "the",
    "their", "them", "then", "there", "these", "they", "this", "those", "through",
    "too", "use", "was", "way", "were", "what", "when", "where", "which", "who",
    "why", "will", "with", "would", "you", "your",
}

document_lock = threading.Lock()
document = None


def _chunks(text, page=None):
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not cleaned:
        return []
    result = []
    start = 0
    while start < len(cleaned):
        end = min(start + MAX_CHUNK_CHARS, len(cleaned))
        if end < len(cleaned):
            boundary = cleaned.rfind(" ", start, end)
            if boundary > start + MAX_CHUNK_CHARS // 2:
                end = boundary
        result.append({"text": cleaned[start:end], "page": page})
        if end == len(cleaned):
            break
        start = max(start + 1, end - CHUNK_OVERLAP)
    return result


def extract_document(filename, data):
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf":
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ValueError("This PDF is password-protected. Upload an unlocked copy.")
        chunks = []
        for page_number, page in enumerate(reader.pages, start=1):
            chunks.extend(_chunks(page.extract_text() or "", page_number))
    elif suffix == ".docx":
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            xml = ElementTree.fromstring(archive.read("word/document.xml"))
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        paragraphs = []
        for paragraph in xml.findall(".//w:p", ns):
            value = "".join(node.text or "" for node in paragraph.findall(".//w:t", ns))
            if value.strip():
                paragraphs.append(value)
        chunks = _chunks("\n".join(paragraphs))
    elif suffix in {".txt", ".md"}:
        text = data.decode("utf-8-sig")
        chunks = _chunks(text)
    else:
        raise ValueError("Unsupported file type. Choose a PDF, DOCX, TXT, or MD file.")

    if not chunks:
        raise ValueError("No readable text was found in this document.")
    return {"name": Path(filename).name, "chunks": chunks}


def find_relevant_chunks(chunks, question, limit=5):
    terms = set(re.findall(r"[a-z0-9]{2,}", question.lower())) - STOP_WORDS
    if not terms:
        return []
    scored = []
    for index, chunk in enumerate(chunks):
        words = re.findall(r"[a-z0-9]{2,}", chunk["text"].lower())
        word_set = set(words)
        overlap = terms & word_set
        if not overlap:
            continue
        score = sum(1 + min(words.count(term), 3) * 0.1 for term in overlap)
        if chunk["text"].lower().find(question.lower()) >= 0:
            score += 2
        scored.append((score, index, chunk))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [chunk for _, _, chunk in scored[:limit]]


def ask_ollama(question, history, excerpts):
    context = "\n\n".join(
        "[Page {0}]\n{1}".format(chunk["page"], chunk["text"])
        if chunk["page"] is not None
        else "[Excerpt {0}]\n{1}".format(index + 1, chunk["text"])
        for index, chunk in enumerate(excerpts)
    )
    messages = [
        {
            "role": "system",
            "content": (
                "Answer the user's question using only the document excerpts below. "
                "If the answer is not supported by these excerpts, say you could not find it "
                "in the document. For PDF sources, cite supporting pages as [Page N]. "
                "Do not invent page citations. Be clear and concise.\n\n"
                "DOCUMENT EXCERPTS:\n" + context
            ),
        }
    ]
    for item in history[-8:]:
        if isinstance(item, dict) and item.get("role") in {"user", "assistant"}:
            content = item.get("content")
            if isinstance(content, str) and content.strip():
                messages.append({"role": item["role"], "content": content[:4000]})
    messages.append({"role": "user", "content": question})
    payload = json.dumps(
        {"model": OLLAMA_MODEL, "messages": messages, "stream": False}
    ).encode("utf-8")
    request = urllib.request.Request(
        OLLAMA_URL.rstrip("/") + "/api/chat",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.URLError as error:
        raise RuntimeError(
            "Can't reach Ollama. Start Ollama and make sure the selected model is installed."
        ) from error
    except (TimeoutError, json.JSONDecodeError) as error:
        raise RuntimeError("Ollama timed out or returned an invalid response.") from error

    answer = result.get("message", {}).get("content")
    if not isinstance(answer, str) or not answer.strip():
        raise RuntimeError("Ollama returned an empty answer.")
    return answer.strip()


def check_ollama():
    request = urllib.request.Request(OLLAMA_URL.rstrip("/") + "/api/tags")
    try:
        with urllib.request.urlopen(request, timeout=1) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        return False, False
    available = result.get("models", [])
    model_available = any(
        isinstance(item, dict)
        and item.get("name", "").split(":")[0] == OLLAMA_MODEL.split(":")[0]
        for item in available
    )
    return True, model_available


class RequestHandler(BaseHTTPRequestHandler):
    def log_message(self, format_string, *args):
        print("%s - %s" % (self.address_string(), format_string % args))

    def _send_json(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self, limit):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as error:
            raise ValueError("Invalid request size.") from error
        if length <= 0 or length > limit:
            raise ValueError("Request is empty or too large.")
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ValueError("Request must contain valid JSON.") from error

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/status":
            with document_lock:
                current = document
            ollama_running, model_available = check_ollama()
            self._send_json(
                200,
                {
                    "document": current["name"] if current else None,
                    "model": OLLAMA_MODEL,
                    "ollamaRunning": ollama_running,
                    "modelAvailable": model_available,
                },
            )
            return

        filename = "index.html" if path in {"/", "/index.html"} else unquote(path).lstrip("/")
        if filename not in {"index.html", "styles.css", "app.js"}:
            self.send_error(404)
            return
        content_types = {
            "index.html": "text/html; charset=utf-8",
            "styles.css": "text/css; charset=utf-8",
            "app.js": "text/javascript; charset=utf-8",
        }
        try:
            body = (ROOT / filename).read_bytes()
        except OSError:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_types[filename])
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; connect-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        global document
        path = urlparse(self.path).path
        if path == "/api/upload":
            self._upload()
        elif path == "/api/chat":
            self._chat()
        elif path == "/api/clear":
            with document_lock:
                document = None
            self._send_json(200, {"ok": True})
        else:
            self._send_json(404, {"error": "Not found."})

    def _upload(self):
        global document
        try:
            request = self._read_json(MAX_UPLOAD_BYTES * 4 // 3 + 1024)
            filename = request.get("name")
            encoded = request.get("data")
            if not isinstance(filename, str) or not isinstance(encoded, str):
                raise ValueError("Choose a document to upload.")
            if len(encoded) > MAX_UPLOAD_BYTES * 2:
                raise ValueError("File is too large. Maximum size is 15 MB.")
            import base64

            data = base64.b64decode(encoded, validate=True)
            if not data or len(data) > MAX_UPLOAD_BYTES:
                raise ValueError("File is empty or larger than 15 MB.")
            parsed = extract_document(filename, data)
        except (ValueError, KeyError, zipfile.BadZipFile, UnicodeDecodeError) as error:
            self._send_json(400, {"error": str(error)})
            return
        except Exception as error:
            if isinstance(error, (OSError, EOFError)):
                self._send_json(400, {"error": "The document could not be read."})
                return
            raise
        with document_lock:
            document = parsed
        self._send_json(
            200,
            {
                "name": parsed["name"],
                "chunks": len(parsed["chunks"]),
                "characters": sum(len(chunk["text"]) for chunk in parsed["chunks"]),
            },
        )

    def _chat(self):
        try:
            request = self._read_json(MAX_CHAT_BYTES)
            question = request.get("question")
            history = request.get("history", [])
            if not isinstance(question, str) or not question.strip():
                raise ValueError("Type a question first.")
            if len(question) > 4000:
                raise ValueError("Keep your question under 4,000 characters.")
            if not isinstance(history, list):
                raise ValueError("Invalid conversation history.")
            with document_lock:
                current = document
            if current is None:
                raise ValueError("Upload a document before asking a question.")
            excerpts = find_relevant_chunks(current["chunks"], question)
            if not excerpts:
                self._send_json(
                    200,
                    {"answer": "I couldn't find relevant information for that question in this document."},
                )
                return
            answer = ask_ollama(question.strip(), history, excerpts)
            self._send_json(200, {"answer": answer})
        except ValueError as error:
            self._send_json(400, {"error": str(error)})
        except RuntimeError as error:
            self._send_json(503, {"error": str(error)})


if __name__ == "__main__":
    server = ThreadingHTTPServer((HOST, PORT), RequestHandler)
    print("Document chat is running at http://%s:%s" % (HOST, PORT))
    print("Ollama model: %s" % OLLAMA_MODEL)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping document chat.")
        server.server_close()
