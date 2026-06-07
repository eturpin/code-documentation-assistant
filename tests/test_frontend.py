"""Frontend behavior, driven through the real components in a real browser.

Each test creates a <chat-message>, feeds it the same events the server streams, and
asserts on the resulting DOM — no mocks, no backend.
"""


def make_message(harness, events, final_text=None):
    """Create an assistant message, apply events, finalize, return the element handle."""
    return harness.evaluate_handle(
        """([events, finalText]) => {
            const m = document.createElement('chat-message');
            m.setAttribute('role', 'assistant');
            document.querySelector('.messages').append(m);
            for (const e of events) m.applyEvent(e);
            if (finalText !== null) m.text = finalText;
            else m.finalize();
            return m;
        }""",
        [events, final_text],
    )


def test_tool_calls_collapse_into_one_group(harness):
    msg = make_message(
        harness,
        [
            {"type": "tool_call", "name": "grep", "args": {"pattern": "x"}, "result": "r1"},
            {"type": "tool_result", "name": "grep", "result": "r1"},
            {"type": "tool_call", "name": "read_file", "args": {"path": "a.py"}, "result": "r2"},
            {"type": "tool_result", "name": "read_file", "result": "r2"},
        ],
    )
    assert msg.evaluate("m => m.querySelectorAll('details.tools').length") == 1
    assert msg.evaluate("m => m.querySelector('details.tools > summary').textContent") == "🔧 2 tool calls"
    assert msg.evaluate("m => m.querySelectorAll('.tool-list .tool').length") == 2


def test_references_collapse_to_a_count(harness):
    items = [{"path": f"src/f{i}.py", "start": i, "end": i + 5, "url": f"http://x/{i}"} for i in range(3)]
    msg = make_message(harness, [{"type": "references", "items": items}])
    group = msg.evaluate(
        """m => {
            const g = m.querySelector('details.refs-group');
            return { summary: g.querySelector(':scope > summary').textContent,
                     open: g.open, pills: g.querySelectorAll('.refs a').length };
        }"""
    )
    assert group == {"summary": "3 references", "open": False, "pills": 3}


def test_interstitial_preamble_is_dropped(harness):
    # Regression: text streamed before a tool round is planning chatter and must not be
    # glued onto the final answer.
    msg = make_message(
        harness,
        [
            {"type": "token", "text": "I'll explore the codebase systematically for"},
            {"type": "tool_call", "name": "grep", "args": {"pattern": "x"}, "result": "r"},
            {"type": "tool_result", "name": "grep", "result": "r"},
            {"type": "token", "text": "## Review\n\nThe real answer."},
        ],
    )
    answer = msg.evaluate("m => m.querySelector('.answer').innerText").strip()
    assert "systematically" not in answer
    assert answer == "Review\n\nThe real answer."


def test_linkify_only_matches_real_repo_files(harness):
    links = harness.evaluate(
        """() => {
            Object.assign(window.refConfig,
                { repoUrl: 'https://github.com/o/r', headSha: 'abc123', files: new Set(['src/signer.py']) });
            const div = document.createElement('div');
            div.textContent = 'see src/signer.py:10-20 but not nope/missing.py:3';
            document.body.append(div);
            window.linkifyRefs(div);
            return [...div.querySelectorAll('a.ref-link')].map(a => ({ text: a.textContent, href: a.href }));
        }"""
    )
    assert len(links) == 1  # only the path that exists in the repo
    assert links[0]["text"] == "src/signer.py:10-20"
    assert links[0]["href"] == "https://github.com/o/r/blob/abc123/src/signer.py#L10-L20"
