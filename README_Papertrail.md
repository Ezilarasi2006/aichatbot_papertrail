# Papertrail – AI Document Chatbot

Papertrail is a local AI chatbot that allows users to upload documents and ask questions about their content using Python and Ollama (`llama3.2`).

## 1. Features
- Upload PDF, DOCX, TXT and MD files.
- Ask questions about documents.
- Generate summaries.
- Extract important information.
- Runs locally on your computer.

## 2. Requirements
- Windows 10/11
- Python 3
- VS Code
- Ollama
- llama3.2 model

## 3. First-Time Setup

Open the project folder in VS Code:

```powershell
cd "$env:USERPROFILE\OneDrive\Desktop\aichatbot"
```

Create virtual environment:

```powershell
py -m venv .venv
```

Activate it:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\Activate.ps1
```

Install packages:

```powershell
py -m pip install -r requirements.txt
```

Download the Ollama model (only once):

```powershell
ollama pull llama3.2
```

## 4. Run the Project

Every time you want to use Papertrail:

```terminal
.\.venv\Scripts\Activate.ps1
py app.py
```

Open your browser:

**http://127.0.0.1:8000**

Keep the terminal open while using the chatbot.

## 5. Stop the Project

Press `Ctrl + C` in the terminal.

## 6. Troubleshooting

- **Model not found:** Run `ollama list`.
- **Ollama connection error:** Make sure Ollama is running.
- **Slow response:** Try asking shorter questions.
- **Port error:** Stop the previous server.
- **PDF text missing:** Scanned PDFs may require OCR.

## 7. Project Files

| File | Purpose |
|---|---|
| `app.py` | Python backend |
| `index.html` | Webpage structure |
| `styles.css` | Page design |
| `app.js` | Chat functionality |
| `requirements.txt` | Python packages |
| `test_app.py` | Tests |
| `.venv` | Virtual environment |

**Default model:** llama3.2  
**Local URL:** http://127.0.0.1:8000