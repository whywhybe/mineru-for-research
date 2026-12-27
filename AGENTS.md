# Bilingual README maintenance

- Update `README.en.md` and `README.zh-CN.md` together whenever the public documentation changes. Keep instructions, examples, defaults, privacy guidance, limitations, and verification claims equivalent. Review both languages for meaning and natural wording.
- Keep corresponding Markdown blocks in the same order. Use the same commands, inline code, numbers, and link destinations. The first four blocks are the banner, language links, introduction, and start of the guide.
- Keep the homepage in Simplified Chinese only. Center the language switch under the banner on both pages. Show the current language in bold and link to the other guide (`README.md` for Chinese, `README.en.md` for English).
- Run `python scripts/sync_readme.py` to generate `README.md` from `README.zh-CN.md`, then run `python scripts/sync_readme.py --check`. The check covers navigation, structure, technical literals, and the generated page. It cannot verify the translation.
- Include both guides and the generated `README.md` in the same change. Edit the source guides instead of editing the generated homepage directly.
