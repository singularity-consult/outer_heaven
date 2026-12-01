# Diary: Danish CV drafts and a cover letter for a senior data engineer role

Benny asked for three Danish drafts of his CV, each aimed at one job ad, plus a cover letter. The source was an English CV in PDF that he had used for another application. The employer, the clients in the CV and the content of the letter are left out of this entry on purpose: the diary repo is public.

## Step 1: Build three Danish drafts and a cover letter

**Author:** main

### Prompt Context

**Speaker:** Benny
**Verbatim prompt:** "[path to an earlier CV, omitted] skriv på dansk målrettet [employer]. skriv derefter et følgebrev"
**Benny's own words:** not applicable, Benny typed the prompt
**Interpretation:** Translate the CV to Danish, aim it at the ad, give three drafts to choose from (asked for in the prompt before this one), then write one cover letter.
**Inferred intent:** Get a strong application out before the deadline, and choose an angle by comparing finished documents.

### What I did

I had a web-fetch agent read the job ad. I read the source CV as PDF and found that it had no .docx of its own. The closest Word file with the same layout was the original file behind the earlier freelance-bid drafts (see `2026-11-27-tailored-cv-drafts-for-freelance-bid.md`).

Instead of writing a new script, I imported the `Doc` class and helpers from that earlier `build.py` and wrote a new `build.py` next to the new drafts. It holds all content in Danish as data, translates the section headings, the education and language tables and the skill levels, and builds three drafts: the full CV with a new angle, a version that opens with a requirement-to-evidence table, and a short version with only the latest engagements in full. The cover letter is a second small script that loads the last sent cover letter and replaces the text paragraph by paragraph, so the layout stays the same.

I verified each file through Word COM (page count and PDF export) and read the PDFs back. A small python-docx script checked every file for empty bullet paragraphs and long dashes.

### Why

Reusing the earlier builder kept the layout identical to what Benny already sends, and kept the work to content only. Reading back the rendered PDF caught two layout defects that a text dump alone would have hidden.

### What worked

Word COM worked this time. `ExportAsFixedFormat` produced the PDFs in a few seconds, and the Read tool could read the PDFs as text and images, so I had a real visual check. In the earlier session the same route hung.

Monkey-patching two methods on the imported `Doc` class (`__init__` to clear the spacer text, `skills` to translate the "Level" header) fixed the defects without touching the earlier script, which belongs to an already sent document.

### What didn't work

`SaveAs` with a `[ref]` argument failed in PowerShell:

```
Exception setting "SaveAs": Cannot convert the "...\CV_..._udkast1_fuldt_cv_vinklet.pdf" value of type "psobject" to type "Object".
```

The fix was `ExportAsFixedFormat($pdf, 17)` with `$pdf` cast to `[string]`.

The first render showed a stray line, "Kimball data modelling", as the last bullet of every experience row. The cause: the earlier builder takes its spacer template from the last paragraph of an experience row in the source file, and in that file the last paragraph is a real bullet with text. After I cleared the text, the spacer was still an empty bullet, because the paragraph keeps its numbering. The final fix was to build without spacers.

`python -I` (isolated mode) could not import `docx`, because the package is installed in the user site-packages that `-I` turns off:

```
ModuleNotFoundError: No module named 'docx'
```

I ran from the scratchpad without `-I`. The files were Benny's own, not downloaded data.

The first version of that check, an inline Python heredoc, failed on a backslash in a path split:

```
SyntaxError: unexpected character after line continuation character
```

I moved the check into a file.

### What I learned

- The spacer bug was not new. A text scan of the CV sent for the freelance bid found the same stray line 21 times. That document went out without anyone seeing it, because that session had no render path. A render, or a scan for repeated lines, should be part of every build of this kind.
- When a source document has no editable original, check for a sibling file with the same layout before rebuilding the layout from scratch.
- A CV claim needs a source. Every addition beyond the source CV came from either the earlier sent drafts that Benny had approved, or the project status. Gaps against the ad (automated tests, Spark tuning at scale, monitoring) were named in the handover instead of being filled with text.

### What was tricky

The source CV and the earlier sent CV disagree on two end dates. I kept the source CV's dates, as the prompt named that file, and asked Benny which dates are correct. He answered after he had sent the application, so the sent CV carries one end date that he has since corrected.

### What warrants review

The earlier `build.py` still has the spacer defect for anyone who calls `make_table` with the default `spacer=True`. It was left unchanged on purpose, because it documents what was sent.

### Future work

Fix the spacer default in the earlier builder, or move the shared helpers to one place, before the next CV build. Bring the master CV's end dates in line with what Benny confirmed.
