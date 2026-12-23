"""Template filters for rendering news article content safely."""

import re
from html import escape
from html.parser import HTMLParser
from urllib.parse import urlparse

from django import template
from django.template.defaultfilters import linebreaksbr
from django.utils.safestring import mark_safe

register = template.Library()

_HTML_TAG_RE = re.compile(r"<[a-zA-Z/][^>]*>")

# Tags that are allowed through the sanitizer. Anything else is dropped (content kept).
ALLOWED_TAGS = {
    "p", "br", "h1", "h2", "h3", "h4", "h5", "h6",
    "strong", "b", "em", "i", "u", "s", "strike",
    "blockquote", "ul", "ol", "li",
    "a", "img",
    "table", "thead", "tbody", "tr", "th", "td",
    "hr", "div", "span", "pre", "code",
    "figure", "figcaption", "sub", "sup",
}

# Tags whose content should be removed entirely (not just the tag).
DROP_CONTENT_TAGS = {"script", "iframe", "object", "embed", "style", "noscript", "form"}

VOID_TAGS = {"br", "hr", "img"}

ALLOWED_ATTRS = {
    "a": {"href", "title", "target", "rel", "class"},
    "img": {"src", "alt", "title", "width", "height", "class"},
    "table": {"class", "border", "cellpadding", "cellspacing"},
    "th": {"colspan", "rowspan", "scope", "class"},
    "td": {"colspan", "rowspan", "class"},
    "col": {"span"},
    "colgroup": {"span"},
    "div": {"class", "style"},
    "span": {"class", "style"},
    "p": {"class", "style"},
    "h1": {"class", "style"},
    "h2": {"class", "style"},
    "h3": {"class", "style"},
    "h4": {"class", "style"},
    "h5": {"class", "style"},
    "h6": {"class", "style"},
    "blockquote": {"class", "style"},
    "ul": {"class", "style"},
    "ol": {"class", "style"},
    "li": {"class", "style"},
    "pre": {"class"},
    "code": {"class"},
    "figure": {"class"},
    "figcaption": {"class"},
}

# Global attributes allowed on any allowed tag.
GLOBAL_ALLOWED_ATTRS = {"class"}

_SAFE_URL_SCHEMES = {"http", "https", "mailto", "tel", ""}
# Relative URLs (no scheme) are allowed.

# CSS properties we allow in style attributes (CKEditor uses these for color/alignment).
_ALLOWED_STYLE_PROPS = {
    "color", "background-color", "text-align", "font-size", "font-weight",
    "font-style", "text-decoration", "margin", "margin-left", "margin-right",
    "margin-top", "margin-bottom", "padding", "padding-left", "padding-right",
    "padding-top", "padding-bottom", "border", "border-collapse", "border-color",
    "border-width", "border-style", "width", "height", "max-width", "min-width",
    "list-style-type", "vertical-align", "line-height", "white-space",
}

_DANGEROUS_CSS_RE = re.compile(
    r"expression\s*\(|url\s*\(|javascript\s*:|@import|behavior\s*:|vbscript\s*:|moz-binding",
    re.IGNORECASE,
)


def _is_safe_url(value: str) -> bool:
    if value is None:
        return False
    raw = value.strip()
    if not raw:
        return False
    lower = raw.lower()
    # Block protocol-relative URLs to be conservative.
    if lower.startswith("//"):
        return False
    # Allow relative URLs.
    if raw.startswith("/") or raw.startswith("#") or raw.startswith("?"):
        return "javascript:" not in lower and "vbscript:" not in lower
    parsed = urlparse(raw)
    scheme = (parsed.scheme or "").lower()
    if scheme not in _SAFE_URL_SCHEMES:
        return False
    if "javascript:" in lower or "vbscript:" in lower:
        return False
    # Reject odd strings that parse as scheme but weren't caught.
    if scheme == "" and re.match(r"^[a-zA-Z][a-zA-Z0-9+.\-]*:", raw):
        return False
    return True


def _sanitize_style(value: str) -> str:
    """Return a sanitized style value or empty string."""
    if not value:
        return ""
    if _DANGEROUS_CSS_RE.search(value):
        return ""
    # Keep only allowed properties.
    kept = []
    for part in value.split(";"):
        part = part.strip()
        if not part or ":" not in part:
            continue
        prop, val = part.split(":", 1)
        prop = prop.strip().lower()
        val = val.strip()
        if not prop or not val:
            continue
        if prop not in _ALLOWED_STYLE_PROPS:
            continue
        if _DANGEROUS_CSS_RE.search(val):
            continue
        # Disallow characters that can break out of attributes/markup.
        if any(c in val for c in ['<', '>', '"', "'", "\\"]):
            continue
        kept.append(f"{prop}: {val}")
    return "; ".join(kept)


class _NewsHTMLSanitizer(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.out = []
        self._skip_stack = []  # stack of tags whose content is being dropped

    def handle_starttag(self, tag, attrs):
        tag = (tag or "").lower()
        if tag in DROP_CONTENT_TAGS:
            self._skip_stack.append(tag)
            return
        if self._skip_stack:
            return
        if tag not in ALLOWED_TAGS:
            return  # drop tag, keep content

        allowed = set(ALLOWED_ATTRS.get(tag, set())) | GLOBAL_ALLOWED_ATTRS
        safe_attrs = []
        for name, value in attrs:
            if value is None:
                continue
            name = (name or "").lower()
            if name.startswith("on"):
                continue
            if name not in allowed:
                continue
            if name in ("href", "src"):
                if not _is_safe_url(value):
                    continue
            if name == "style":
                value = _sanitize_style(value)
                if not value:
                    continue
            safe_attrs.append((name, value))

        # Force rel on target=_blank links.
        attr_dict = dict(safe_attrs)
        if tag == "a" and attr_dict.get("target") == "_blank":
            rel_parts = set((attr_dict.get("rel", "") or "").split())
            rel_parts.update(["noopener", "noreferrer"])
            attr_dict["rel"] = " ".join(sorted(rel_parts))
            safe_attrs = list(attr_dict.items())

        attr_str = "".join(f' {name}="{escape(value, quote=True)}"' for name, value in safe_attrs)
        if tag in VOID_TAGS:
            self.out.append(f"<{tag}{attr_str} />")
        else:
            self.out.append(f"<{tag}{attr_str}>")

    def handle_endtag(self, tag):
        tag = (tag or "").lower()
        if tag in DROP_CONTENT_TAGS:
            # Pop matching drop tag (and anything nested above it).
            for i in range(len(self._skip_stack) - 1, -1, -1):
                if self._skip_stack[i] == tag:
                    del self._skip_stack[i:]
                    break
            return
        if self._skip_stack:
            return
        if tag not in ALLOWED_TAGS or tag in VOID_TAGS:
            return
        self.out.append(f"</{tag}>")

    def handle_startendtag(self, tag, attrs):
        tag_lower = (tag or "").lower()
        if tag_lower in DROP_CONTENT_TAGS:
            return
        if self._skip_stack:
            return
        if tag_lower not in ALLOWED_TAGS:
            return

        allowed = set(ALLOWED_ATTRS.get(tag_lower, set())) | GLOBAL_ALLOWED_ATTRS
        safe_attrs = []
        for name, value in attrs:
            if value is None:
                continue
            name = (name or "").lower()
            if name.startswith("on"):
                continue
            if name not in allowed:
                continue
            if name in ("href", "src"):
                if not _is_safe_url(value):
                    continue
            if name == "style":
                value = _sanitize_style(value)
                if not value:
                    continue
            safe_attrs.append((name, value))

        attr_dict = dict(safe_attrs)
        if tag_lower == "a" and attr_dict.get("target") == "_blank":
            rel_parts = set((attr_dict.get("rel", "") or "").split())
            rel_parts.update(["noopener", "noreferrer"])
            attr_dict["rel"] = " ".join(sorted(rel_parts))
            safe_attrs = list(attr_dict.items())

        attr_str = "".join(f' {name}="{escape(value, quote=True)}"' for name, value in safe_attrs)
        self.out.append(f"<{tag_lower}{attr_str} />")

    def handle_data(self, data):
        if self._skip_stack:
            return
        self.out.append(escape(data))

    def handle_entityref(self, name):
        if self._skip_stack:
            return
        self.out.append(f"&{name};")

    def handle_charref(self, name):
        if self._skip_stack:
            return
        self.out.append(f"&#{name};")

    def handle_comment(self, data):
        # Drop comments.
        return

    def get_html(self):
        return "".join(self.out)


def sanitize_news_html(html: str) -> str:
    parser = _NewsHTMLSanitizer()
    parser.feed(str(html))
    parser.close()
    return parser.get_html()


@register.filter(name="news_content")
def news_content(value):
    """
    Render news content safely.

    - If the content contains HTML tags (CKEditor-authored), sanitize and return safe HTML.
    - If the content is legacy plain text, escape and preserve line breaks.
    """
    if value is None:
        return ""
    text = str(value)
    if not text.strip():
        return ""

    if _HTML_TAG_RE.search(text):
        return mark_safe(sanitize_news_html(text))

    # Legacy plain text: escape + preserve line breaks.
    return mark_safe(linebreaksbr(escape(text)))
