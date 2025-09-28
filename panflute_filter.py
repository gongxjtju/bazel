import re
from functools import partial

import panflute as pf


def handle_math_label(el: pf.Math, doc: pf.Doc):
    text = pf.stringify(el.parent)
    m = re.search(r"{#(eq:[^\s|}]*)}$", text)
    if not m:
        return
    math_id = m.group(1)
    # Remove trailing label markup inside the parent container
    try:
        del el.parent.content[1:]
    except Exception:
        pass

    return [
        pf.RawInline(
            f"\\begin{{equation}}{el.text}\\label{{{math_id}}}\n\\end{{equation}}",
            format="latex",
        )
    ]


def merge_refs(cite_ids):
    cite_text = ",".join(cite_ids)
    return pf.RawInline(f"\\cref{{{cite_text}}}", format="latex")


def handle_cite(el: pf.Cite, doc: pf.Doc):
    prefix_groups = {"eq:": [], "fig:": [], "tbl:": []}
    other_citations = []

    for citation in el.citations:
        matched = False
        for prefix, group in prefix_groups.items():
            if citation.id.startswith(prefix):
                group.append(citation.id)
                matched = True
                break
        if not matched:
            other_citations.append(citation)

    result_inlines = []
    for group in prefix_groups.values():
        if group:
            result_inlines.append(merge_refs(group))
    if other_citations:
        result_inlines.append(pf.Cite(citations=other_citations))

    return result_inlines


def handle_lstlisting_code(el: pf.CodeBlock, doc: pf.Doc):
    width = el.attributes.get("width", 1)
    height = el.attributes.get("height", 1)
    language = el.attributes.get("language", "Python")
    text = re.sub(r"^(---\n.*?---\n)", "", el.text, flags=re.DOTALL | re.MULTILINE)

    return pf.RawBlock(
        f"\\begin{{adjustbox}}{{max width={width}\\textwidth,max height={height}\\textheight,keepaspectratio}}\n"
        f"\\begin{{lstlisting}}[language={language}]\n"
        f"{text}\n\\end{{lstlisting}}\n\\end{{adjustbox}}",
        format="latex",
    )


def latex_wrap(class_name: str):
    """Return corresponding LaTeX open/close commands for each class"""
    wrappers = {
        # inline commands
        "highlight": ("{\\highlight{", "}}"),
        "alert": ("{\\alert{", "}}"),
        "red": ("{\\color{red}{", "}}"),
        "blue": ("{\\color{blue}{", "}}"),
        "underlinea": ("\\underline{{", "}}"),
        # sizing (inline/block-safe)
        "footnotesize": ("{\\footnotesize ", "}"),
        "scriptsize": ("{\\scriptsize ", "}"),
        "tiny": ("{\\tiny ", "}"),
        # spacers/controls
        "hfill": ("\\hfill ", " "),
        "pause": ("\\pause ", " "),
        "note": ("\\note{{", "}}"),
        "onslide": ("\\onslide<2->{", "}"),
        # environments
        "onslide-e": ("\\begin{onslide}<2->", "\\end{onslide}"),
        "dingautolist": ("\\begin{dingautolist}", "\\end{dingautolist}"),
        "centering": ("\\begin{center}", "\\end{center}"),
        "itemize": ("\\begin{itemize}", "\\end{itemize}"),
        "exampleblock": ("\\begin{exampleblock}", "\\end{exampleblock}"),
        "example": ("\\begin{exampleblock}{}", "\\end{exampleblock}"),
        "theorem": ("\\begin{theorem}", "\\end{theorem}"),
        "proof": ("\\begin{proof}", "\\end{proof}"),
        "definition": ("\\begin{definition}", "\\end{definition}"),
    }
    return wrappers.get(class_name, (None, None))


def wrap_content_inline(content, open_cmd, close_cmd):
    return [pf.RawInline(open_cmd, format="latex")] + list(content) + [pf.RawInline(close_cmd, format="latex")]


def wrap_content_block(content, open_cmd, close_cmd):
    return [pf.RawBlock(open_cmd, format="latex")] + list(content) + [pf.RawBlock(close_cmd, format="latex")]


def wrap_content_list(content, open_cmd, close_cmd):
    def process_bullet_list(bullet_list):
        items = []
        for child in bullet_list:
            if isinstance(child, pf.ListItem):
                first_block = child.content[0]
                first_block.content.insert(0, pf.RawInline("\\item ", format="latex"))
                items.append(first_block)
        return items

    processed = []
    for item in content:
        if isinstance(item, pf.BulletList):
            processed.extend(process_bullet_list(item.content))
        else:
            processed.append(item)

    return [pf.RawBlock(open_cmd, format="latex")] + list(processed) + [pf.RawBlock(close_cmd, format="latex")]


def combine_latex_parameter(class_name: str, open_cmd: str, arg: str):
    if class_name in ["onslide", "onslide-e"]:
        return open_cmd.replace("<2->", arg)
    return open_cmd + arg


def apply_latex_wrapper(cls: str, el: pf.Div, content):
    open_cmd, close_cmd = latex_wrap(cls)
    if not (open_cmd and close_cmd):
        return None

    arg = el.attributes.pop(f"{cls}-arg", None)
    if arg:
        open_cmd = combine_latex_parameter(cls, open_cmd, arg)

    if cls in ["dingautolist", "itemize"]:
        return wrap_content_list(content, open_cmd, close_cmd)
    return wrap_content_block(content, open_cmd, close_cmd)


def handle_span(el: pf.Span, doc: pf.Doc):
    content = list(el.content)
    for cls in reversed(el.classes):
        open_cmd, close_cmd = latex_wrap(cls)
        if open_cmd and close_cmd:
            arg = el.attributes.get(f"{cls}-arg")
            if arg:
                open_cmd = combine_latex_parameter(cls, open_cmd, arg)
            content = wrap_content_inline(content, open_cmd, close_cmd)
    return content


def handle_latex_env(el: pf.Div, doc: pf.Doc):
    content = list(el.content)
    unprocessed = pf.Div()
    for cls in reversed(el.classes):
        wrapped = apply_latex_wrapper(cls, el, content)
        if wrapped is not None:
            content = wrapped
        else:
            unprocessed.classes.append(cls)
    if len(unprocessed.classes) > 0:
        unprocessed.attributes = el.attributes
        unprocessed.content.extend(content)
        return unprocessed
    return content


def handle_router(el, doc: pf.Doc):
    fmt = doc.format
    el_type = type(el)

    if el_type is pf.Math and el.format == "DisplayMath":
        return handle_math_label(el, doc)
    if el_type is pf.Cite:
        return handle_cite(el, doc)
    if el_type is pf.CodeBlock and "lstlisting" in el.classes:
        return handle_lstlisting_code(el, doc)

    if el_type is pf.Span:
        classes = el.classes
        if fmt == "beamer" and len(classes) == 1 and "handout" in classes:
            return []
        return handle_span(el, doc)

    if el_type is pf.Div:
        classes = el.classes
        if fmt == "beamer" and len(classes) == 1 and "handout" in classes:
            return []
        return handle_latex_env(el, doc)

    if fmt != "beamer":
        if el_type is pf.Header and not el.content:
            return []
        if el_type is pf.HorizontalRule:
            return []
        if el_type is pf.Para and len(el.content) == 5:
            if pf.stringify(el, newlines=False) == ". . .":
                return pf.Para(pf.Space())


def prepare(doc: pf.Doc):
    meta = doc.get_metadata()
    for key in ["title", "subtitle"]:
        value = meta.get(key)
        if not value:
            continue
        doc.metadata[key] = pf.RawInline(value, format="latex")

    author = meta.get("author", [])
    if isinstance(author, list):
        return
    institute = meta.get("institute")
    email = meta.get("email")
    separator = "\\\\\n"

    if doc.format != "beamer":
        content = [author] if author else []
        if institute:
            content += [separator] + [institute]
        if email:
            content += [email]
        doc.metadata["author"] = pf.MetaInlines(pf.RawInline(separator.join(content), format="latex"))
    else:
        if email:
            separator = "\\\\\n\\vspace{6pt}"
            content = [institute, email]
            doc.metadata["institute"] = pf.MetaInlines(pf.RawInline(separator.join(content), format="latex"))


def finalize(doc: pf.Doc):
    pass


def main(doc: pf.Doc | None = None):
    return pf.run_filters([handle_router], prepare=prepare, finalize=finalize, doc=doc)


if __name__ == "__main__":
    main()

