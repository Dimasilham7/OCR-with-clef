from app.services.ocr import (
    cleanup_markdown,
    detect_mime,
    page_quality,
    preprocess_image,
    to_b64_obj,
)


def test_detect_mime_from_extension():
    assert detect_mime("cv.pdf", None) == "application/pdf"
    assert detect_mime("scan.JPG", "application/octet-stream") == "image/jpeg"


def test_cleanup_markdown():
    text = "pengalam-\nan kerja\n\n\nExtra"
    assert "pengalaman kerja" in cleanup_markdown(text)


def test_page_quality_and_preprocess(sample_png_bytes):
    page = page_quality("short")
    assert page.low_quality is True
    processed, ctype = preprocess_image(sample_png_bytes)
    assert ctype == "image/jpeg"
    assert processed[:2] == b"\xff\xd8"
    obj = to_b64_obj(processed, ctype)
    assert obj["content_type"] == "image/jpeg"
    assert obj["base64"]
