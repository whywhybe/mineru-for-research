# Bilingual README maintenance

- Update `README.en.md` and `README.zh-CN.md` together whenever the public documentation changes. Keep instructions, examples, defaults, privacy guidance, limitations, and verification claims equivalent. Review both languages for meaning and natural wording.
- Keep corresponding Markdown blocks in the same order. Use the same commands, inline code, numbers, and link destinations. The first four blocks are the banner, language links, introduction, and start of the guide.
- Run `python scripts/sync_readme.py` to rebuild the bilingual homepage. Run `python scripts/sync_readme.py --check` before publishing. The check covers structure, technical literals, and the generated page. It cannot verify the translation.
- Include both guides and the generated `README.md` in the same change. Keep the banner and both language links visible. Edit the source guides instead of editing the generated homepage directly.
