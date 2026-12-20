"""Streamlit interface for policy and actuary-grounded Q&A."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv
from groq import Groq

from documents import (
    MAX_FILE_BYTES,
    SUPPORTED_EXTENSIONS,
    Passage,
    extract_passages,
    passages_from_text,
)
from image_ocr import ocr_image
from prompts import ANSWER_PROMPT, QUERY_PROMPT
from retrieval import retrieve


ROOT = Path(__file__).resolve().parent
KNOWLEDGE_BASE = ROOT / "knowledge_base"
DEFAULT_MODEL = "openai/gpt-oss-120b"

load_dotenv(ROOT / ".env")
st.set_page_config(page_title="Insurance Policy Q&A", page_icon="📄", layout="centered")


@st.cache_data(show_spinner=False)
def parse_document(name: str, data: bytes, kind: str) -> tuple[list[Passage], list[str]]:
    return extract_passages(name, data, kind)


def setting(name: str, default: str = "") -> str:
    value = os.getenv(name)
    if value:
        return value
    try:
        return str(st.secrets.get(name, default))
    except Exception:  # Streamlit raises when no secrets file exists.
        return default


def read_documents(
    policy_file,
    actuary_files,
    image_texts: list[str],
) -> tuple[list[Passage], list[Passage], list[str], str]:
    policy: list[Passage] = []
    actuary: list[Passage] = []
    warnings: list[str] = []
    fingerprint = hashlib.sha256()

    items: list[tuple[str, bytes, str]] = []
    if policy_file is not None:
        items.append((policy_file.name, policy_file.getvalue(), "policy"))
    for uploaded in actuary_files:
        items.append((uploaded.name, uploaded.getvalue(), "actuary"))
    if KNOWLEDGE_BASE.exists():
        for path in sorted(KNOWLEDGE_BASE.iterdir()):
            if path.is_file() and path.name != "README.md" and path.suffix.lower() in SUPPORTED_EXTENSIONS:
                if path.stat().st_size > MAX_FILE_BYTES:
                    warnings.append(f"{path.name} exceeds the 20 MB per-file limit.")
                    continue
                items.append((path.name, path.read_bytes(), "actuary"))

    for name, data, kind in items:
        fingerprint.update(kind.encode())
        fingerprint.update(name.encode())
        fingerprint.update(data)
        try:
            passages, file_warnings = parse_document(name, data, kind)
            (policy if kind == "policy" else actuary).extend(passages)
            warnings.extend(file_warnings)
        except Exception as exc:
            warnings.append(f"Could not read {name}: {exc}")
    for number, reviewed_text in enumerate(image_texts, 1):
        fingerprint.update(f"policy image {number}".encode())
        fingerprint.update(reviewed_text.encode())
        policy.extend(
            passages_from_text(
                f"Policy image {number}", reviewed_text, "policy", f"image {number}"
            )
        )
    return policy, actuary, warnings, fingerprint.hexdigest()


def ask_groq(client: Groq, model: str, messages: list[dict[str, str]]) -> str:
    completion = client.chat.completions.create(
        model=model,
        messages=messages,
        temperature=0,
    )
    content = completion.choices[0].message.content
    if not content:
        raise RuntimeError("Groq returned an empty answer. Please retry.")
    return content.strip()


def answer_question(
    key: str,
    model: str,
    question: str,
    history: list[dict[str, str]],
    policy: list[Passage],
    actuary: list[Passage],
) -> tuple[str, list[tuple[str, Passage]]]:
    client = Groq(api_key=key)
    recent_questions = [item["content"] for item in history if item["role"] == "user"][-2:]
    query_input = f"Earlier questions: {recent_questions}\nLatest question: {question}"
    english_query = ask_groq(
        client,
        model,
        [
            {"role": "system", "content": QUERY_PROMPT},
            {"role": "user", "content": query_input},
        ],
    )
    search_query = f"{question} {english_query}"
    selected_policy = retrieve(search_query, policy, limit=6)
    selected_actuary = retrieve(search_query, actuary, limit=3)

    sources: list[tuple[str, Passage]] = [
        (f"P{index}", passage) for index, passage in enumerate(selected_policy, 1)
    ] + [
        (f"A{index}", passage) for index, passage in enumerate(selected_actuary, 1)
    ]
    context = "\n\n".join(
        f"[{label}] {passage.source}, {passage.location} ({passage.kind})\n{passage.text}"
        for label, passage in sources
    ) or "No relevant excerpts were retrieved."
    conversation = "\n".join(
        f"User: {item['content']}" for item in history[-6:] if item["role"] == "user"
    )
    answer = ask_groq(
        client,
        model,
        [
            {"role": "system", "content": ANSWER_PROMPT},
            {
                "role": "user",
                "content": (
                    f"Recent user questions (for context only):\n{conversation or 'None'}\n\n"
                    f"Latest question: {question}\n\nRetrieved excerpts:\n{context}"
                ),
            },
        ],
    )
    return answer, sources


def show_sources(sources: list[tuple[str, Passage]]) -> None:
    if not sources:
        return
    with st.expander("Source passages"):
        for label, passage in sources:
            st.markdown(f"**[{label}] {passage.source} · {passage.location}**")
            st.caption(passage.text)


st.title("Insurance Policy Q&A")
st.caption("Ask in English, Hindi, or Hinglish. Answers cite the uploaded policy and reviewed actuary material.")

with st.sidebar:
    st.header("Documents")
    policy_file = st.file_uploader("Insurance policy document", type=["pdf", "docx", "txt", "md"])
    policy_images = st.file_uploader(
        "Policy images (optional)",
        type=["png", "jpg", "jpeg", "tif", "tiff"],
        accept_multiple_files=True,
        help="Images are OCR'd on the app server. Review the text before it can be sent to Groq.",
    )
    actuary_files = st.file_uploader(
        "Actuary guidance (optional)",
        type=["pdf", "docx", "txt", "md"],
        accept_multiple_files=True,
    )
    st.caption("You can also place reviewed guidance in the knowledge_base folder.")
    model = st.text_input("Groq model", value=setting("GROQ_MODEL", DEFAULT_MODEL))
    if st.button("Clear chat"):
        st.session_state.messages = []
        st.rerun()

image_texts: list[str] = []
images_ready = True
if policy_images:
    image_hash = hashlib.sha256()
    for uploaded in policy_images:
        image_hash.update(uploaded.name.encode())
        image_hash.update(uploaded.getvalue())
    image_signature = image_hash.hexdigest()
    if st.session_state.get("image_signature") != image_signature:
        st.session_state.image_signature = image_signature
        st.session_state.approved_image_texts = None
        st.session_state.image_ocr_errors = []
        with st.spinner("Reading images locally..."):
            for number, uploaded in enumerate(policy_images, 1):
                key = f"image_text_{image_signature}_{number}"
                try:
                    st.session_state[key] = ocr_image(uploaded.getvalue())
                except Exception as exc:
                    st.session_state[key] = ""
                    st.session_state.image_ocr_errors.append(
                        f"Image {number}: {exc}. You can type the text manually."
                    )

    st.subheader("Review policy image text")
    st.caption(
        "Remove names, IDs, or any other text you do not want sent to Groq. "
        "The original images are never sent to Groq."
    )
    for error in st.session_state.image_ocr_errors:
        st.warning(error)
    with st.expander("Images and editable OCR text", expanded=True):
        for number, uploaded in enumerate(policy_images, 1):
            st.markdown(f"**Image {number}**")
            st.image(uploaded, width=300)
            st.text_area(
                f"Text to use from image {number}",
                key=f"image_text_{image_signature}_{number}",
                height=170,
            )
        if st.button("Use reviewed image text"):
            proposed = [
                st.session_state[f"image_text_{image_signature}_{number}"].strip()
                for number in range(1, len(policy_images) + 1)
            ]
            if any(proposed):
                st.session_state.approved_image_texts = proposed
            else:
                st.warning("Add readable text for at least one image before continuing.")

    current_texts = [
        st.session_state[f"image_text_{image_signature}_{number}"].strip()
        for number in range(1, len(policy_images) + 1)
    ]
    images_ready = st.session_state.approved_image_texts == current_texts
    if images_ready:
        image_texts = current_texts
        st.success("Reviewed image text is ready. Only this text can be sent to Groq.")
    else:
        st.info("Review the text and select 'Use reviewed image text' to enable chat.")
else:
    st.session_state.image_signature = None
    st.session_state.approved_image_texts = None

policy, actuary, warnings, fingerprint = read_documents(
    policy_file, actuary_files, image_texts
)
if st.session_state.get("document_fingerprint") != fingerprint:
    st.session_state.document_fingerprint = fingerprint
    st.session_state.messages = []

for warning in warnings:
    st.warning(warning)

if policy_file is None and not policy_images:
    st.info("Upload a policy document or policy images to start.")
elif policy_images and not images_ready:
    st.info("Chat is paused until you approve the image text above.")
elif not policy:
    st.error("The policy has no readable text. Try a text PDF or check that OCR is available for scanned pages.")
else:
    st.success(f"Policy ready: {len(policy)} passages. Actuary guidance: {len(actuary)} passages.")

for item in st.session_state.messages:
    with st.chat_message(item["role"]):
        st.markdown(item["content"])
        if item.get("sources"):
            show_sources(item["sources"])

question = st.chat_input("Ask a question about the policy", disabled=not policy or not images_ready)
if question:
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        key = setting("GROQ_API_KEY")
        if not key:
            st.error("Set GROQ_API_KEY in a local .env file or Streamlit secrets, then retry.")
            st.session_state.messages.pop()
        else:
            try:
                with st.spinner("Checking the policy and guidance..."):
                    response, sources = answer_question(
                        key, model, question, st.session_state.messages[:-1], policy, actuary
                    )
                st.markdown(response)
                show_sources(sources)
                st.session_state.messages.append(
                    {"role": "assistant", "content": response, "sources": sources}
                )
            except Exception as exc:
                st.error(f"Could not get an answer from Groq: {exc}")
                st.session_state.messages.pop()
