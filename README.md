# Insurance policy Q&A

A local Streamlit prototype that answers questions about an uploaded insurance policy in English, Hindi, or Hinglish. It can also use reviewed actuarial guidance while keeping policy terms authoritative.

## Run

Use Python 3.11–3.13. From this folder:

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` and set your `GROQ_API_KEY`, then run:

```bash
streamlit run app.py
```

If Homebrew reports `externally-managed-environment`, the virtual environment is not active. From this folder, run `.venv/bin/python -m pip install -r requirements.txt` directly. Do not use `pip3` with the system Python.

You can use Streamlit secrets instead of `.env`. The default answer model is `openai/gpt-oss-120b`; change `GROQ_MODEL` if your Groq account uses another supported multilingual model.

## Documents and prompts

Upload one policy document in the sidebar, or upload multiple policy images (PNG, JPG, or TIFF). Images are OCR'd with Tesseract on the app server. Review and remove sensitive text in each editable OCR box, then click **Use reviewed image text**. Chat stays paused while the image text is unapproved or has unsaved edits. Only the approved text passages, with generic labels such as `Policy image 1`, go to Groq; the image bytes and original image filenames do not. OCR currently uses English language data; check numbers and dates carefully, and install other Tesseract language packs if the policy images themselves use other scripts.

Upload actuarial guidance in the sidebar for the current session, or place files in `knowledge_base/` to load them on each run. PDF, DOCX, TXT, and Markdown files are supported, up to 20 MB each. `knowledge_base/knowledge.md` is a starter general reference marked as awaiting actuary review; replace or revise it with approved material before relying on it as expert guidance.

The app uses one Groq call to rewrite Hindi/Hinglish questions as English search terms, and another to answer from retrieved passages. The policy and actuarial answer rules are separate in `prompts.py`; edit them to match the actuary's review. Policy answers cite page numbers for PDFs. For DOCX, TXT, and Markdown, citations identify the document rather than a page.

Scanned English PDF pages are OCR'd when PyMuPDF can access Tesseract. Install Tesseract on the host if OCR is needed. Hindi scanned pages require Hindi Tesseract language data and a change to the OCR language setting in `documents.py`.

The retriever is a lightweight BM25 text search. It suits a first version with one policy and a small guidance library. For a larger or more multilingual library, replace it with multilingual embeddings and add evaluation questions reviewed by the actuary.

## Data handling

Uploaded documents stay in the Streamlit session and its in-process cache. Uploaded images and their OCR text are handled by the Streamlit app server; approved text is held in session state. If the app is hosted remotely, the images still travel from the user's browser to that server. Retrieved text passages and questions are sent to Groq to generate answers. Before using real customer policies in production, review data retention, access control, and the provider's data handling terms. The app explains documents; it does not approve claims.
