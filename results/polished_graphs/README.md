# Presentation graphs

All 14 graphs use the same restrained chart design: clear axes, readable labels, consistent series colors and markers, and measured values. Original data tables are copied without changing any values.

Start with **Graph_Guide.docx** (Word) or **Graph_Guide.html** (browser). The guide explains each graph, rates its usefulness, and recommends a short class-presentation sequence. SVGs are in `svg/`; exact point tables and source hashes are in `data/`.

Worker-count charts 01/02/09 use an explicitly labelled log₂ x axis, so doubling steps 1/2/4/8/16/32/64 are equally spaced. Other axes are linear. All y axes start at zero. Light shaded bands show the middle half of five run-level results; these are not confidence intervals or new observations. Plot 08 is a single staged event and 12 includes a labelled derived reference line. No curves are smoothed and no new experiments were run.

Regenerate from the workspace root with `python tools/polish_graphs.py`.
