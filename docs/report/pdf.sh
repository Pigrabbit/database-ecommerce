#!/usr/bin/env bash
# Build docs/report/build/report.pdf and docs/report/build/revision-log.pdf.
# Needs uv and Node (npx downloads mermaid-cli and md-to-pdf, each with its own Chromium, on first run).
set -euo pipefail
cd "$(dirname "$0")"

uv run --project ../.. python build.py

rm -rf build
mkdir -p build/charts
cp ../../perf/charts/*.png build/charts/
# md-to-pdf serves only files under the markdown's folder, so the charts are copied next to it.
sed 's#(\.\./\.\./perf/charts/#(charts/#g' report.md > build/report.md
uv run --project ../.. python -c "
import sys; sys.argv = ['']
from build import rewrite_links, ROOT
text = (ROOT / 'docs' / 'REVISIONS.md').read_text()
(ROOT / 'docs' / 'report' / 'build' / 'revision-log.md').write_text(rewrite_links(text, ROOT / 'docs'))
"

npx -y -p @mermaid-js/mermaid-cli@12.2.0 mmdc -i build/report.md -o build/report.rendered.md -e svg -q

PDF_OPTIONS='{"format":"Letter","margin":{"top":"16mm","bottom":"16mm","left":"14mm","right":"14mm"},"printBackground":true}'
npx -y md-to-pdf@5.2.5 build/report.rendered.md --stylesheet pdf.css --pdf-options "$PDF_OPTIONS"
mv build/report.rendered.pdf build/report.pdf

LANDSCAPE='{"format":"Letter","landscape":true,"margin":{"top":"14mm","bottom":"14mm","left":"12mm","right":"12mm"},"printBackground":true}'
npx -y md-to-pdf@5.2.5 build/revision-log.md --stylesheet pdf.css --pdf-options "$LANDSCAPE"

ls -l build/*.pdf
