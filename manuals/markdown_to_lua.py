#!/usr/bin/env python3
# -*- coding: utf-8 -*-

# Requires mistune >= 3.0 (tested with 3.1.4)
# On Debian/Ubuntu: apt install python3-mistune

import re
import mistune

if not hasattr(mistune, "create_markdown"):
    raise RuntimeError(
        "This script requires mistune >= 3.0 (installed: %s)" % mistune.__version__
    )

__version__ = "1.1"


def wiki_link_plugin(md):
    def parse_wiki_link(inline, m, state):
        state.append_token({"type": "wiki_link", "raw": m.group(0)})
        return m.end()

    md.inline.register(
        "wiki_link",
        r"\[([\s\S]+?\|[\s\S]+?)\](?!\])",
        parse_wiki_link,
        before="link",
    )


def preprocess_markdown(src):
    """
    Adapt mistune 3 whitespace handling to the mistune 0.8 output this script
    was originally written for.
    """
    lines = src.split("\n")
    out = []
    in_code = False
    in_list = False
    list_content_indent = 0
    for i, line in enumerate(lines):
        if line.lstrip().startswith("```"):
            in_code = not in_code
            out.append(line)
            continue
        if not in_code:
            if line.strip() == "":
                in_list = False
                out.append(line)
                continue
            marker = re.match(r"^(\s*)([-*+]|\d+[.)])\s+", line)
            if marker:
                in_list = True
                list_content_indent = (
                    len(marker.group(1)) + len(marker.group(2)) + 1
                )
            elif in_list:
                n = len(line) - len(line.lstrip(" "))
                if n > list_content_indent:
                    line = line[:n] + "\x00" * (n - list_content_indent) + line[n:]
            nxt = lines[i + 1] if i + 1 < len(lines) else ""
            block_end = (
                nxt.strip() == ""
                or nxt.lstrip().startswith(("#", "```"))
                or re.match(r"^\s*([-*+]|\d+[.)])\s", nxt)
            )
            if line.lstrip().startswith("#"):
                line = line.rstrip()
            elif block_end:
                line = re.sub(r" +$", lambda m: "\x00" * len(m.group(0)), line)
            elif line.endswith(" ") and not line.endswith("  "):
                line = line[:-1] + "\x00"
            line = re.sub(r"^(\s*\d+)\)", r"\1\\)", line)
            if "\t" in line and not line.startswith("\t"):
                line = line.replace("\t", " ")
        out.append(line)
    return "\n".join(out)


class MarkdownToLua:
    def __init__(self):
        self.item_name = ""
        self.plan_table = ""
        self.is_first_header = True
        self.text_chunck = []
        self.lTitle = []
        self.lText = []
        self.lItemName = []
        self.lPlanTable = []
        print("Markdown-to-Lua v%s" % __version__)

    def m2l_formspec_escape(self, text):
        text = text.replace("\x00", " ")
        text = text.replace("\\", "")
        text = text.replace("[", "\\\\[")
        text = text.replace("]", "\\\\]")
        text = text.replace(";", "\\\\;")
        text = text.replace(",", "\\\\,")
        text = text.replace('"', '\\"')
        text = text.replace('\n', '\\n')
        return text

    def m2l_add_last_paragraph(self):
        """
        Used to add a text block before the next header or at the end of the document
        """
        self.lText.append(self.text_chunck)
        self.text_chunck = []
        self.lItemName.append(self.item_name)
        self.item_name = ""
        self.lPlanTable.append(self.plan_table)
        self.plan_table = ""
    ##
    ## Inline Level
    ##
    def render_inline(self, tokens):
        out = []
        for tok in tokens:
            out.append(self.render_inline_token(tok))
        return "".join(out)

    def render_inline_token(self, tok):
        t = tok["type"]
        if t == "text":
            return self.m2l_formspec_escape(tok.get("raw", ""))
        if t in ("softbreak", "linebreak"):
            return "\\n"
        if t in ("strong", "emphasis"):
            return "*%s*" % self.m2l_formspec_escape(
                self.render_inline(tok.get("children", []))
            )
        if t == "codespan":
            return "'%s'" % self.m2l_formspec_escape(tok.get("raw", "").strip())
        if t == "link":
            """
            Used for plans and images:
            [myimage](/image/)
            [myplan](/plan/)
            """
            attrs = tok.get("attrs") or {}
            link = attrs.get("url", "")
            content = self.render_inline(tok.get("children", []))
            if link == "/image/":
                self.item_name = content
            elif link == "/plan/":
                self.plan_table = content
            return content
        if t == "image":
            return ""
        if t == "wiki_link":
            """
            Used for plans and images:
            [myimage|image]
            [myplan|plan]
            """
            text = re.match(r"\[([\s\S]+?\|[\s\S]+?)\](?!\])", tok.get("raw", "")).group(1)
            name, itype = text.split("|")
            if itype == "image":
                self.item_name = name
            elif itype == "plan":
                self.plan_table = name
            return ""
        if t == "inline_html":
            return ""
        return tok.get("raw", "")

    ##
    ## Block Level
    ##
    def render_blocks(self, tokens):
        for tok in tokens:
            t = tok["type"]
            if t == "heading":
                if not self.is_first_header:
                    self.m2l_add_last_paragraph()
                self.is_first_header = False
                text = self.render_inline(tok.get("children", []))
                level = tok["attrs"]["level"]
                self.lTitle.append("%u,%s" % (level, self.m2l_formspec_escape(text)))
            elif t == "paragraph":
                text = self.render_inline(tok.get("children", []))
                lines = text.split("\\n") + [""]
                self.text_chunck.extend(lines)
            elif t == "list":
                body = "".join(self.render_list_item(it) for it in tok.get("children", []))
                lines = body.split("\n")
                self.text_chunck.extend(lines)
            elif t == "block_code":
                text = self.m2l_formspec_escape(tok.get("raw", "").strip())
                lines = text.split("\\n")
                lines = ["    " + item for item in lines]
                self.text_chunck.extend(lines)
                self.text_chunck.append("")
            elif t == "thematic_break":
                self.text_chunck.append("\n----------------------------------------------------\n")
            elif t == "blank_line":
                pass
            elif t == "block_quote":
                self.render_blocks(tok.get("children", []))

    def render_block_inline(self, tokens):
        out = []
        for tok in tokens:
            t = tok["type"]
            if t in ("block_text", "paragraph"):
                out.append(self.render_inline(tok.get("children", [])))
            elif t == "list":
                out.append("".join(self.render_list_item(it) for it in tok.get("children", [])))
            else:
                out.append(self.render_inline_token(tok))
        return "".join(out)

    def render_list_item(self, tok):
        text = self.render_block_inline(tok.get("children", []))
        return "  - %s\n" % text.strip()

    def parse_md_file(self, src_name):
        print(" - Read MD file '%s'" % src_name)
        md = mistune.create_markdown(renderer=None, plugins=[wiki_link_plugin])
        with open(src_name, "r", encoding="utf-8") as f:
            tokens = md(preprocess_markdown(f.read()))
        self.render_blocks(tokens)
        self.m2l_add_last_paragraph()

    def lua_table(self, key, lData):
        lOut = []
        lOut.append("  %s = {" % key)
        for line in lData:
            lOut.append('    "%s",' % line)
        lOut.append("  }")
        return "\n".join(lOut)

    def lua_text_table(self, key, lData):
        lOut = []
        lOut.append("  %s = {" % key)
        for lines in lData:
            for line in lines[:-1]:
                line = line.replace('<br>', '\\n')
                lOut.append('    "%s\\n"..' % line)
            if len(lines) > 0:
                lOut.append('    "%s\\n",' % lines[-1])
            else:
                lOut.append('    "",')
        lOut.append("  }")
        return "\n".join(lOut)

    def gen_lua_file(self, dest_name):
        print(" - Write Lua file '%s'" % dest_name)
        lOut = []
        s = ",\n".join([self.lua_table("titles", self.lTitle),
                self.lua_text_table("texts", self.lText),
                self.lua_table("images", self.lItemName),
                self.lua_table("plans", self.lPlanTable)])
        open(dest_name, "w").write("return {\n%s\n}" % s)
        print("done.")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_DE.md")
m2l.gen_lua_file("../doc/manual_DE.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ta1_DE.md")
m2l.gen_lua_file("../doc/manual_ta1_DE.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ta2_DE.md")
m2l.gen_lua_file("../doc/manual_ta2_DE.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ta3_DE.md")
m2l.gen_lua_file("../doc/manual_ta3_DE.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ta4_DE.md")
m2l.gen_lua_file("../doc/manual_ta4_DE.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ta5_DE.md")
m2l.gen_lua_file("../doc/manual_ta5_DE.lua")


m2l = MarkdownToLua()
m2l.parse_md_file("./manual_EN.md")
m2l.gen_lua_file("../doc/manual_EN.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ta1_EN.md")
m2l.gen_lua_file("../doc/manual_ta1_EN.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ta2_EN.md")
m2l.gen_lua_file("../doc/manual_ta2_EN.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ta3_EN.md")
m2l.gen_lua_file("../doc/manual_ta3_EN.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ta4_EN.md")
m2l.gen_lua_file("../doc/manual_ta4_EN.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ta5_EN.md")
m2l.gen_lua_file("../doc/manual_ta5_EN.lua")


m2l = MarkdownToLua()
m2l.parse_md_file("./manual_FR.md")
m2l.gen_lua_file("../doc/manual_FR.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ta1_FR.md")
m2l.gen_lua_file("../doc/manual_ta1_FR.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ta2_FR.md")
m2l.gen_lua_file("../doc/manual_ta2_FR.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ta3_FR.md")
m2l.gen_lua_file("../doc/manual_ta3_FR.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ta4_FR.md")
m2l.gen_lua_file("../doc/manual_ta4_FR.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ta5_FR.md")
m2l.gen_lua_file("../doc/manual_ta5_FR.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_pt-BR.md")
m2l.gen_lua_file("../doc/manual_pt-BR.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ta1_pt-BR.md")
m2l.gen_lua_file("../doc/manual_ta1_pt-BR.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ta2_pt-BR.md")
m2l.gen_lua_file("../doc/manual_ta2_pt-BR.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ta3_pt-BR.md")
m2l.gen_lua_file("../doc/manual_ta3_pt-BR.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ta4_pt-BR.md")
m2l.gen_lua_file("../doc/manual_ta4_pt-BR.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ta5_pt-BR.md")
m2l.gen_lua_file("../doc/manual_ta5_pt-BR.lua")


m2l = MarkdownToLua()
m2l.parse_md_file("./manual_RU.md")
m2l.gen_lua_file("../doc/manual_RU.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ta1_RU.md")
m2l.gen_lua_file("../doc/manual_ta1_RU.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ta2_RU.md")
m2l.gen_lua_file("../doc/manual_ta2_RU.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ta3_RU.md")
m2l.gen_lua_file("../doc/manual_ta3_RU.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ta4_RU.md")
m2l.gen_lua_file("../doc/manual_ta4_RU.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ta5_RU.md")
m2l.gen_lua_file("../doc/manual_ta5_RU.lua")


m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ES.md")
m2l.gen_lua_file("../doc/manual_ES.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ta1_ES.md")
m2l.gen_lua_file("../doc/manual_ta1_ES.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ta2_ES.md")
m2l.gen_lua_file("../doc/manual_ta2_ES.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ta3_ES.md")
m2l.gen_lua_file("../doc/manual_ta3_ES.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ta4_ES.md")
m2l.gen_lua_file("../doc/manual_ta4_ES.lua")

m2l = MarkdownToLua()
m2l.parse_md_file("./manual_ta5_ES.md")
m2l.gen_lua_file("../doc/manual_ta5_ES.lua")
