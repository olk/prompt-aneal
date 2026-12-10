"""Result rendering: seven tabs with downloads."""

import json
from typing import Any

import streamlit as st


def render_results(result: dict[str, Any] | None) -> None:
    if result is None:
        return
    n_inputs = len(result.get("author_inputs", []))
    n_warnings = len(result.get("warnings", []))
    if n_inputs or n_warnings:
        st.warning(f"{n_inputs} author input(s) needed · {n_warnings} warning(s)")
    name = result.get("metadata", {}).get("name", "prompt")
    tabs = st.tabs(
        [
            "Enhanced prompt",
            "System / user template",
            "Applied rules",
            "Author inputs",
            "Metadata",
            "Tests",
            "Warnings",
        ]
    )
    with tabs[0]:
        st.code(result.get("enhanced_prompt", ""), language="markdown")
        st.download_button(
            "Download .md",
            data=result.get("enhanced_prompt", ""),
            file_name=f"{name}.md",
            mime="text/markdown",
        )
    with tabs[1]:
        if result.get("system_prompt"):
            st.code(result.get("system_prompt", ""), language="markdown")
            st.code(result.get("user_template", ""), language="markdown")
            st.download_button(
                "Download user_template.md.j2",
                data=result.get("user_template", ""),
                file_name=f"{name}.md.j2",
                mime="text/markdown",
            )
            if result.get("chain_templates"):
                st.code(
                    result["chain_templates"].get("step1_assessment", ""),
                    language="markdown",
                )
                st.code(
                    result["chain_templates"].get("step2_plan", ""), language="markdown"
                )
            for variant in result.get("variants", []):
                st.code(variant.get("prompt", ""), language="markdown")
        else:
            st.caption(
                "Single prompt: split_mode auto selects system/user only for recurring use (A2.35)"
            )
    with tabs[2]:
        st.dataframe(
            [
                {
                    "advice_id": r.get("advice_id"),
                    "stage": r.get("stage"),
                    "action": r.get("action"),
                    "detail": r.get("detail"),
                }
                for r in result.get("applied_rules", [])
            ]
        )
    with tabs[3]:
        st.dataframe(
            [
                {
                    "advice_id": a.get("advice_id"),
                    "field": a.get("field"),
                    "placeholder": a.get("placeholder"),
                    "reason": a.get("reason"),
                }
                for a in result.get("author_inputs", [])
            ]
        )
    with tabs[4]:
        st.json(result.get("metadata", {}))
        st.json(result.get("changelog_stub", {}))
        st.download_button(
            "Download metadata.json",
            data=json.dumps(result.get("metadata", {}), indent=2),
            file_name=f"{name}.metadata.json",
            mime="application/json",
        )
    with tabs[5]:
        st.dataframe(
            [
                {
                    "input_type": t.get("input_type"),
                    "input": t.get("input"),
                    "expected_behavior": t.get("expected_behavior"),
                    "must_contain": t.get("must_contain"),
                    "must_not_contain": t.get("must_not_contain"),
                    "fails_if": t.get("fails_if"),
                }
                for t in result.get("tests", [])
            ]
        )
    with tabs[6]:
        for warning in result.get("warnings", []):
            st.warning(warning)
