def chunk_pages(pages, max_words=200, overlap=40):
    """Split each page into overlapping passages of about 200 words.

    Chunks never cross a page boundary, so every chunk has exactly one
    page number. That's what makes the citation links accurate.
    The overlap means a sentence cut at the end of one chunk also
    appears at the start of the next, so ideas don't get split in half.
    """
    chunks = []
    step = max_words - overlap
    for page in pages:
        words = page["text"].split()
        if not words:
            continue  # skip empty pages
        for start in range(0, len(words), step):
            piece = words[start : start + max_words]
            chunks.append({"page": page["page"], "text": " ".join(piece)})
            if start + max_words >= len(words):
                break  # this chunk reached the end of the page
    return chunks
