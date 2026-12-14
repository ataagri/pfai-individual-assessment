#!/bin/sh
# Render every diagram in docs/diagrams: a PDF for the report (vector, sharp at any size)
# and a PNG beside the source for the repository. Needs Graphviz (`brew install graphviz`).
# Run from the project folder:  sh docs/diagrams/build.sh
set -e
for source in docs/diagrams/*.dot; do
    name=$(basename "$source" .dot)
    dot -Tpdf "$source" -o "report/latex/figures/diagram_$name.pdf"
    dot -Tpng -Gdpi=150 "$source" -o "docs/diagrams/$name.png"
    echo "Rendered $name"
done
