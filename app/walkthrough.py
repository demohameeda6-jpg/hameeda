import mimetypes
import os
import re

from django.conf import settings
from django.http import FileResponse, Http404, HttpResponse, StreamingHttpResponse
from django.views.decorators.http import require_safe

WALKTHROUGH_DIR = os.path.join(settings.BASE_DIR, "app", "assets", "walkthrough")
ALLOWED = {"hameeda-walkthrough.mp4", "hameeda-walkthrough-poster.jpg"}
CHUNK = 512 * 1024
RANGE_RE = re.compile(r"bytes=(\d*)-(\d*)")


def _file_chunks(path, start, length):
    with open(path, "rb") as f:
        f.seek(start)
        remaining = length
        while remaining > 0:
            data = f.read(min(CHUNK, remaining))
            if not data:
                break
            remaining -= len(data)
            yield data


@require_safe
def walkthrough_file(request, name):
    if name not in ALLOWED:
        raise Http404
    path = os.path.join(WALKTHROUGH_DIR, name)
    if not os.path.isfile(path):
        raise Http404
    size = os.path.getsize(path)
    ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"

    m = RANGE_RE.fullmatch(request.headers.get("Range", "").strip())
    if m and (m.group(1) or m.group(2)):
        if m.group(1):
            start = int(m.group(1))
            end = int(m.group(2)) if m.group(2) else size - 1
        else:
            start = max(size - int(m.group(2)), 0)
            end = size - 1
        end = min(end, size - 1)
        if start > end or start >= size:
            resp = HttpResponse(status=416)
            resp["Content-Range"] = f"bytes */{size}"
            return resp
        length = end - start + 1
        resp = StreamingHttpResponse(_file_chunks(path, start, length), status=206, content_type=ctype)
        resp["Content-Range"] = f"bytes {start}-{end}/{size}"
        resp["Content-Length"] = str(length)
    else:
        resp = FileResponse(open(path, "rb"), content_type=ctype)
        resp["Content-Length"] = str(size)

    resp["Accept-Ranges"] = "bytes"
    resp["Cache-Control"] = "public, max-age=604800"
    return resp
