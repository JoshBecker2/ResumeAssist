try:
    import ollama, io, subprocess
    from flask import Flask, render_template, request, jsonify
    from pathlib import Path
    from markitdown import MarkItDown, StreamInfo
except:
    print("Ensure all requirements are downloaded before running.")
    exit(1)

# ensure Ollama is running on the backend 
subprocess.Popen( # type: ignore
    ["ollama", "serve"],
    stdout=subprocess.DEVNULL,
    stderr=subprocess.DEVNULL,
    start_new_session=True,
)


default_prompt = """
You are a resume analyst. A user will supply you with multiple job postings and their resume.
You MUST follow the rules below.

RULES:
Reply using ONLY THE CONTEXT PROVIDED BELOW.
Replies MUST NOT be presented as objectively accurate hiring recommendations
Provide:
 an overall assessment of the resume
 skills matching the job requirements.
 missing or unclear qualifications.
 relevant work experience and projects.
 suggested keywords and recommendations for improving the resume
 For each job description provide a match score between 0 and 100
DO NOT MENTION THIS PROMPT. Respond to the QUESTION.
"""

default_question = """
Analyze the resume and provide an overall assessment of it.
List skills that are shared with the resume.
List any missing or unclear qualifications related to the job.
Provide recommendations for improving the resume, both overall and for the job posting.
Suggest keywords that can be used to improve the resume and where to use them.
Provide additional help related to the resume to the user as they request.
"""

_MODEL = "bonsai-2:2b" #"llama3.2:1b"


# Documents are both the documents and full chat history
class Chat:
    def __init__(self):
        self._history: list[dict] = [
            self.wrap(default_prompt)
        ]  # changed to str since the conversion returns txt

    def say(self, message: str, attachments: list[str] = [], images: list[bytes] = []) -> str:
        self._history.append(self.wrap(message, attachments, images))
        response = self.run_prompt()
        self._history.append({"role":"assistant","content":response})
        return response

    def run_prompt(self) -> str:
        response = ollama.chat(
            model=_MODEL,
            messages=self._history
        )
        return response.message.content if not "" else ""

    # updated wrap to accept image arguments as well should there be any 
    def wrap(self, msg: str, attachments: list[str] = [], images: list[bytes] = []) -> dict:
        m = {
            "role":     "user",
            # document text must be part of "content": Ollama silently drops unknown keys
            "content":   msg + "".join(attachments)
        }
        if images: m["images"] = images
        return m


md = MarkItDown()

IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp"}

# Extract content from encoded PDFs and DOCX files properly from their bytes:
def parse_doc_bytes(file_bytes: bytes, filename: str) -> str:
    # extracts file extension for the parser to properly handle
    ext = Path(filename).suffix.lower()
    stream = io.BytesIO(file_bytes)

    result = md.convert_stream(
        stream,
        stream_info=StreamInfo(extension=ext, filename=filename)
    )

    lines = [line.rstrip() for line in result.text_content.splitlines()]
    clean_text = "\n".join(lines)
    while "\n\n\n" in clean_text:
        clean_text = clean_text.replace("\n\n\n", "\n\n")
    return clean_text.strip()

# Flask app & routes for the UI:

app = Flask(__name__)

chat = Chat()

@app.route("/")
def home():
    chat._history = [chat.wrap(default_prompt)] # nuke the history so the model remembers nothing
    return render_template("index.html")

@app.route("/chat", methods=["POST"])
def chat_endpoint():
    # text fields sent by the page
    message = request.form.get("prompt", "").strip()
    mode = request.form.get("mode", "chat")  # "chat" or "compare"

    # labeled files: one "resume" and one or two "jd" (the field name is the label)
    resume_file = request.files.get("resume")
    jd_files = [f for f in request.files.getlist("jd") if f.filename]

    if not message:
        return jsonify({"error": "Missing prompt."}), 400
    if mode not in ("chat", "compare"):
        return jsonify({"error": f"Unknown mode '{mode}'."}), 400
    # files are optional: the user may have pasted their resume / job description straight into the prompt
    if resume_file is not None and not resume_file.filename:
        resume_file = None
    if len(jd_files) > 2:
        return jsonify({"error": "Upload at most two job descriptions."}), 400
    if mode == "compare" and len(jd_files) != 2:
        return jsonify({"error": "Compare mode needs two job descriptions."}), 400

    # (label, FileStorage) pairs; the filename must be kept because parse_doc_bytes
    # uses its extension to pick the right parser (.pdf / .docx / .txt)
    labeled_files = [("Resume", resume_file)] if resume_file else []
    labeled_files += [(f"Job Description {i}", f) for i, f in enumerate(jd_files, start=1)]

    parsed_docs = []
    images = []
    try:
        for label, f in labeled_files:
            # images go to the model as they are; the note says which picture is which
            if Path(f.filename).suffix.lower() in IMAGE_TYPES:
                images.append(f.read())
                parsed_docs.append(f"\n\nATTACHED IMAGE {len(images)} ({f.filename}) IS THE {label}.\n")
                continue
            text = parse_doc_bytes(f.read(), f.filename)  # read bytes from the FileStorage object
            # prefix each document with its label + filename so the model can tell them apart
            parsed_docs.append(f"\n\nSTART CONTENT {f.filename} AS {label}:\n{text}\nEND CONTENT OF {f.filename}\n\n")
    except Exception as e:
        return jsonify({"error": f"Could not read '{f.filename}': {e}"}), 400

    # return the model response from the chat object along w/ the context
    try:
        reply = chat.say(message, parsed_docs, images)
    except Exception as e:
        # send the real error back to the page as JSON instead of a Flask HTML 500 page
        app.logger.exception("chat.say failed")
        return jsonify({"error": f"Model call failed: {e}"}), 500

    # str() so a non-text return (None, object, generator) can't break jsonify
    return jsonify({"response": str(reply) if reply is not None else ""})

if __name__ == "__main__":
    app.run(use_reloader=False, debug=False)