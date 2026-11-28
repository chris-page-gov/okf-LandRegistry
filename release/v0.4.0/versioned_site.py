"""Render the versioned release shell and its accessibility routes."""
from html import escape


def pages(title: str, boundary: str, source: str) -> dict[str, str]:
    publication = escape(title)
    safe_source = escape(source, quote=True)
    form = f'<a href="{safe_source}">Open the official Form DB page on GOV.UK</a>'
    question = "Where can I find HM Land Registry’s Form DB and verify its catalogue entry?"
    sections = {
        "index.html": (publication, f"""
<p>{escape(boundary)}</p>
<h2>{question}</h2>
<ol>
<li>Read the <a href="ai-context.json">question and evidence packet</a>.</li>
<li>Check the recorded publisher, rights and observation details in the packet.</li>
<li>{form} for current information.</li>
</ol>
<ul>
<li><a href="okf-explorer.json">Explorer descriptor</a></li>
<li><a href="source/okf-core-0.3-source.tar.gz">Core 0.3 Markdown source archive</a></li>
<li><a href="graph-manifest.json">Governed graph manifest</a></li>
<li><a href="CHECKSUMS.sha256">Candidate checksums</a></li>
</ul>"""),
        "accessibility.html": ("Accessibility", """
<p>Use the skip link to reach the main content with a keyboard. The
catalogue, evidence links and downloads work without JavaScript.</p>
<p>The project records automated and AI-assisted browser checks.
Its human accessibility audit has yet to be completed.</p>
<p>Use the official service’s own accessibility information for its forms
and services.</p>"""),
        "catalogue-index.html": ("Catalogue", f"""
<p>The catalogue contains source dates, rights and access conditions
for the retained metadata records.</p>
<ul><li><a href="data/catalogue.json">Complete catalogue metadata in JSON</a></li>
<li><a href="data/catalogue.csv">Complete catalogue metadata in CSV</a></li>
<li><a href="okf-explorer.json">Explore and search the metadata in OKF Explorer</a></li>
<li>{form}</li></ul>"""),
        "404.html": ("Page unavailable", """
<p>Check the address or return to the <a href="./">candidate overview</a>.</p>"""),
    }
    return {
        name: f"""<!doctype html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'">
<link rel="stylesheet" href="release.css">
<link rel="icon" href="favicon.svg" type="image/svg+xml">
<title>{heading}</title>
</head>
<body>
<a class="skip-link" href="#main">Skip to main content</a>
<header><nav aria-label="Candidate navigation"><ul>
<li><a href="./">Overview</a></li>
<li><a href="catalogue-index.html">Catalogue</a></li>
<li><a href="accessibility.html">Accessibility</a></li>
</ul></nav></header>
<main id="main" tabindex="-1"><h1>{heading}</h1>{body}</main>
<footer><p>Independent metadata-discovery proof of concept. Product 0.4.0 candidate.</p></footer>
</body>
</html>
"""
        for name, (heading, body) in sections.items()
    }


STYLE = """body{font:1.1rem/1.6 system-ui,sans-serif;color:#161a1d;background:#fff;margin:0}
header,main,footer{max-width:46rem;margin:auto;padding:1rem;overflow-wrap:anywhere}
header,footer{background:#f4f6f8}nav ul{display:flex;flex-wrap:wrap;gap:.5rem 1.5rem;list-style:none;padding:0}
a{color:#12487a;text-underline-offset:.16em}a:visited{color:#54216c}
:focus-visible{outline:3px solid #171a1b;outline-offset:3px;background:#ffef99;color:#171a1b}
.skip-link{position:absolute;left:.75rem;top:.75rem;transform:translateY(-200%)}
.skip-link:focus{transform:none;padding:.75rem;background:#ffef99;z-index:1}
li{margin-block:.45rem}h1,h2{line-height:1.24}"""
