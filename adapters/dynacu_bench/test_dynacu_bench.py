"""What the adapter finds of the speech in a page; it needs nothing of the original:

uv run --with pytest pytest adapters/dynacu_bench
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from dynacu_bench.adapter import sentences

PAGE = """<p title="Not this one.">It's shown.</p><script>
const slides = ["Welcome, all.", 'Then the "plan" follows.'], label = "status red";
say(new SpeechSynthesisUtterance("We're done \\u2014 thank you."));
</script>"""


def test_the_sentences_of_a_page_that_speaks_are_those_of_its_scripts():
    said = ["Welcome, all.", 'Then the "plan" follows.', "We're done \u2014 thank you."]
    assert sentences(PAGE) == said
    assert sentences(PAGE.replace("SpeechSynthesisUtterance", "Text")) == []
