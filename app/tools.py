"""
Custom FunctionTools for the Document RAG Agent.

Provides tools for reading PDF artifacts uploaded via adk web and
answering questions based on their extracted text content.
"""

import io
import logging

from google.adk.tools import ToolContext, FunctionTool
import pypdf

logger = logging.getLogger(__name__)


# --- Tool 1: Read and Index PDF ---

async def _read_and_index_pdf(filename: str, tool_context: ToolContext) -> dict:
    """Reads an uploaded PDF artifact, extracts its text, and stores it in session state.

    Call this tool when the user uploads a PDF and asks you to read, load, or
    process it. The filename should match the name of the uploaded artifact.

    Args:
        filename: The exact filename of the uploaded PDF artifact
                  (e.g., "chapter1.pdf").
        tool_context: Injected by ADK — provides access to artifacts and state.

    Returns:
        A dict with a status message confirming the document was loaded,
        or an error message if something went wrong.
    """
    try:
        # Load the artifact from the session's artifact store
        artifact_part = await tool_context.load_artifact(filename)

        if artifact_part is None:
            return {
                "status": "error",
                "message": (
                    f"No artifact found with the name '{filename}'. "
                    "Please make sure the file was uploaded correctly. "
                    "You can check available artifacts using the load_artifacts tool."
                ),
            }

        # Extract binary content and MIME type from the Part's inline_data (Blob)
        if not hasattr(artifact_part, "inline_data") or artifact_part.inline_data is None:
            return {
                "status": "error",
                "message": (
                    f"The artifact '{filename}' does not contain inline data. "
                    "Please try re-uploading the file."
                ),
            }

        mime_type = getattr(artifact_part.inline_data, "mime_type", None) or ""
        if "pdf" not in mime_type.lower():
            return {
                "status": "error",
                "message": (
                    f"The uploaded file '{filename}' does not appear to be a PDF "
                    f"(detected type: {mime_type or 'unknown'}). "
                    "Please upload a valid PDF document."
                ),
            }

        pdf_bytes = artifact_part.inline_data.data

        # Parse PDF and extract text using pypdf
        reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
        pages_text = []
        for page_num, page in enumerate(reader.pages, start=1):
            text = page.extract_text()
            if text:
                pages_text.append(f"--- Page {page_num} ---\n{text}")

        if not pages_text:
            return {
                "status": "error",
                "message": (
                    f"The PDF '{filename}' appears to contain no extractable text. "
                    "It may be a scanned/image-only PDF. Please upload a text-based PDF."
                ),
            }

        full_text = "\n\n".join(pages_text)
        num_pages = len(reader.pages)
        num_chars = len(full_text)

        # Store extracted text in session state for persistence across turns
        tool_context.state["uploaded_doc_text"] = full_text
        tool_context.state["uploaded_doc_name"] = filename

        logger.info(
            "Successfully extracted text from '%s': %d pages, %d characters",
            filename, num_pages, num_chars,
        )

        return {
            "status": "success",
            "message": (
                f"✅ Successfully loaded '{filename}'!\n"
                f"📄 Pages: {num_pages}\n"
                f"📝 Characters extracted: {num_chars:,}\n\n"
                "The document is now ready. You can ask me questions about it, "
                "request a summary, or ask me to generate a lesson module from it."
            ),
        }

    except Exception as e:
        logger.exception("Error processing PDF artifact '%s'", filename)
        return {
            "status": "error",
            "message": f"Failed to process the PDF '{filename}': {str(e)}",
        }


# --- Tool 2: Answer from Document ---

async def _answer_from_document(question: str, tool_context: ToolContext) -> dict:
    """Retrieves the stored document text so the LLM can answer a question from it.

    Call this tool when the user asks a question about a previously uploaded
    document, requests a summary, or wants to generate a lesson from it.

    Args:
        question: The user's question or request about the uploaded document.
        tool_context: Injected by ADK — provides access to session state.

    Returns:
        A dict containing the document text as context for answering,
        or a message asking the user to upload a document first.
    """
    doc_text = tool_context.state.get("uploaded_doc_text")
    doc_name = tool_context.state.get("uploaded_doc_name", "unknown")

    if not doc_text:
        return {
            "status": "no_document",
            "message": (
                "📎 No document has been uploaded yet in this session.\n\n"
                "Please upload a PDF file first, then tell me to read it. "
                "After that, I'll be able to answer your questions!"
            ),
        }

    return {
        "status": "success",
        "document_name": doc_name,
        "question": question,
        "document_content": doc_text,
        "instruction": (
            "Use the document_content above to answer the user's question. "
            "Base your answer strictly on the document content. "
            "If the answer is not found in the document, say so."
        ),
    }


# --- Wrap as FunctionTools for ADK ---

read_and_index_pdf = FunctionTool(func=_read_and_index_pdf)
answer_from_document = FunctionTool(func=_answer_from_document)
