from __future__ import annotations

from pulse.tui.history_theme import HISTORY_CSS
from pulse.tui.home_theme import HOME_CSS
from pulse.tui.palette import (
    BG,
    BG_PANEL,
    BORDER,
    ERROR,
    ERROR_SOFT,
    LIME,
    LIME_MUTED,
    RAISED,
    TEXT,
    TEXT_DIM,
    TEXT_MUTED,
)
from pulse.tui.prompt_theme import PROMPT_CSS
from pulse.tui.settings_theme import SETTINGS_CSS

SCROLL_THUMB = "#38383D"

COCKPIT_CSS = (
    f"""
Screen {{
    background: {BG};
    color: {TEXT};
}}

AppHeader {{
    dock: top;
    height: 1;
    layout: horizontal;
    background: {BG_PANEL};
    padding: 0 2;
    margin-bottom: 1;
}}

AppHeader #run-identity {{
    width: 1fr;
    height: 1;
    text-wrap: nowrap;
    text-overflow: ellipsis;
}}

AppHeader #run-signal {{
    width: auto;
    height: 1;
    margin-left: 2;
}}

#cockpit-body {{
    height: 1fr;
    width: 100%;
    layout: horizontal;
    padding: 0 1;
}}

PhaseSidebar {{
    width: 30%;
    min-width: 30;
    height: 100%;
    background: {BG_PANEL};
    border: round {BORDER};
    padding: 1 1;
    margin-right: 1;
    overflow-y: auto;
}}

PhaseSidebar, LogStream #stream-body, ArtifactPane #artifact-body {{
    scrollbar-size-vertical: 1;
    scrollbar-color: {SCROLL_THUMB};
    scrollbar-color-hover: {LIME_MUTED};
    scrollbar-background: {BG_PANEL};
    scrollbar-background-hover: {BG_PANEL};
}}

PhaseSidebar:focus {{
    border: round {LIME_MUTED};
}}

PhaseSidebar #phase-title {{
    color: {TEXT_MUTED};
    padding-left: 1;
    margin-bottom: 1;
}}

PhaseSidebar #phase-content {{
    width: 100%;
    height: auto;
}}

LogStream {{
    width: 1fr;
    height: 100%;
    background: {BG};
    layout: vertical;
}}

StepHero {{
    height: auto;
    background: {BG_PANEL};
    border: round {BORDER};
    padding: 1 2;
    margin-bottom: 1;
}}

StepHero #hero-top {{
    height: 1;
}}

StepHero #hero-label {{
    width: 1fr;
}}

StepHero #hero-led {{
    width: auto;
}}

StepHero #hero-main {{
    height: auto;
    margin: 1 0 0 0;
}}

StepHero #hero-clock {{
    width: auto;
}}

StepHero #hero-aside {{
    width: 1fr;
    height: auto;
    padding-left: 3;
}}

StepHero #hero-meter {{
    height: auto;
    margin: 1 0;
}}

StepHero #hero-tiles {{
    height: 1;
}}

LogStream.-asking StepHero #hero-meter,
LogStream.-asking StepHero #hero-tiles {{
    display: none;
}}

LogStream.-asking StepHero #hero-main {{
    margin: 1 0 0 0;
}}

StepHero .hero-tile {{
    width: 1fr;
    height: 1;
    background: {RAISED};
    padding: 0 1;
    margin-right: 1;
}}

StepHero #tile-artifacts {{
    margin-right: 0;
}}

LogStream #stream-panel {{
    height: 1fr;
    background: {BG_PANEL};
    border: round {BORDER};
    padding: 1 2;
}}

LogStream:focus #stream-panel {{
    border: round {LIME_MUTED};
}}

LogStream #stream-top {{
    height: 1;
    margin-bottom: 1;
}}

LogStream #stream-title {{
    width: 1fr;
    color: {TEXT_MUTED};
}}

LogStream #stream-count {{
    width: auto;
    color: {TEXT_DIM};
}}

LogStream #stream-body {{
    height: 1fr;
    background: {BG_PANEL};
}}

LogStream #stream-content {{
    width: 100%;
    height: auto;
}}

LogStream #prompt-slot {{
    width: 100%;
    height: auto;
    margin-top: 1;
}}

LogStream.-crowded #stream-panel {{
    display: none;
}}

ArtifactPane {{
    width: 42%;
    min-width: 36;
    height: 100%;
    background: {BG_PANEL};
    border: round {BORDER};
    margin-left: 1;
    padding: 1 0 0 0;
    layout: vertical;
}}

ArtifactPane.-collapsed {{
    width: 8;
    min-width: 8;
    padding: 1 0;
}}

#cockpit-body.artifacts-open PhaseSidebar {{
    width: 22%;
    min-width: 20;
}}

ArtifactPane:focus {{
    border: round {LIME_MUTED};
}}

ArtifactPane #artifact-open {{
    display: none;
    width: 100%;
    height: 1fr;
    color: {TEXT_MUTED};
    text-align: center;
    content-align: center top;
    padding: 1 0;
}}

ArtifactPane.-collapsed:hover {{
    border: round {LIME_MUTED};
}}

ArtifactPane.-collapsed #artifact-open {{
    display: block;
}}

ArtifactPane #artifact-title-row {{
    height: 1;
    width: 100%;
    padding: 0 1;
}}

ArtifactPane #artifact-header {{
    width: 1fr;
    height: 1;
    color: {TEXT_MUTED};
}}

ArtifactPane #artifact-close {{
    width: 3;
    height: 1;
    content-align: right middle;
    color: {TEXT_MUTED};
}}

ArtifactPane #artifact-close:hover {{
    color: {LIME};
}}

ArtifactPane #artifact-meta {{
    height: 1;
    padding: 0 1;
    color: {TEXT_DIM};
    margin-bottom: 1;
}}

ArtifactPane #artifact-tabs {{
    height: 1;
    width: 100%;
    padding: 0 1;
    overflow-x: auto;
}}

ArtifactPane .artifact-tab {{
    width: auto;
    height: 1;
    color: {TEXT_MUTED};
}}

ArtifactPane .artifact-tab.-active {{
    color: {LIME};
    text-style: bold;
}}

ArtifactPane #artifact-body {{
    height: 1fr;
}}

ArtifactPane Markdown {{
    height: auto;
    margin: 0;
    padding: 0 1 1 1;
    background: {BG_PANEL};
    color: {TEXT};
}}

ArtifactPane MarkdownH1 {{
    content-align: left middle;
    color: {TEXT};
    background: {BG_PANEL};
    text-style: bold;
}}

ArtifactPane MarkdownH2, ArtifactPane MarkdownH3 {{
    color: {TEXT};
    background: {BG_PANEL};
    text-style: bold;
}}

ArtifactPane MarkdownH4, ArtifactPane MarkdownH5, ArtifactPane MarkdownH6 {{
    color: {TEXT_MUTED};
    background: {BG_PANEL};
    text-style: bold;
}}

ArtifactPane MarkdownBullet {{
    color: {LIME};
}}

AppFooter {{
    dock: bottom;
    height: 1;
    layout: horizontal;
    background: {BG_PANEL};
    color: {TEXT_MUTED};
    padding: 0 2;
}}

AppFooter #footer-keys {{
    width: 1fr;
    height: 1;
    overflow: hidden;
}}

AppFooter #footer-focus {{
    width: auto;
    height: 1;
}}

OnboardingScreen {{
    background: {BG};
    align: center middle;
}}

OnboardingScreen #onboard-content {{
    width: 80%;
    max-width: 90;
    height: auto;
    align: center middle;
}}

OnboardingScreen .onboard-title {{
    width: 100%;
    color: {LIME};
    text-style: bold;
    text-align: center;
    margin-bottom: 1;
}}

OnboardingScreen .onboard-hint {{
    width: 100%;
    color: {TEXT_MUTED};
    text-align: center;
    margin-bottom: 1;
}}

OnboardingScreen OptionList {{
    width: 100%;
    height: auto;
    max-height: 18;
    background: {BG_PANEL};
    border: solid {BORDER};
    color: {TEXT};
}}

OnboardingScreen OptionList:focus {{
    border: solid {LIME};
}}

OnboardingScreen .onboard-report {{
    width: 100%;
    color: {TEXT_MUTED};
    text-align: left;
    margin-top: 1;
    height: auto;
    max-height: 12;
}}

OnboardingScreen #onboard-input {{
    width: 100%;
    margin-top: 1;
    background: {BG_PANEL};
    border: solid {BORDER};
    color: {TEXT};
}}

OnboardingScreen #onboard-input:focus {{
    border: solid {LIME};
}}

OnboardingScreen .onboard-hint-keys {{
    width: 100%;
    color: {TEXT_MUTED};
    text-align: center;
    margin-top: 1;
}}

ResumeChoiceScreen {{
    align: center middle;
}}

ResumeChoiceScreen #resume-box {{
    width: 62;
    height: auto;
    padding: 1 2;
    background: {BG_PANEL};
    border: solid {LIME};
}}

ResumeChoiceScreen .resume-title {{
    color: {LIME};
    text-style: bold;
    width: 100%;
}}

ResumeChoiceScreen .resume-slug {{
    color: {TEXT};
    width: 100%;
}}

ResumeChoiceScreen .resume-summary {{
    color: {TEXT_MUTED};
    width: 100%;
    margin-bottom: 1;
}}

ResumeChoiceScreen OptionList {{
    width: 100%;
    height: auto;
    background: {BG_PANEL};
    border: none;
    color: {TEXT};
}}

ResumeChoiceScreen OptionList:focus {{
    border: none;
}}

ResumeChoiceScreen OptionList > .option-list--option-highlighted,
ResumeChoiceScreen OptionList:focus > .option-list--option-highlighted {{
    background: {LIME_MUTED};
    color: {TEXT};
    text-style: bold;
}}

ResumeChoiceScreen .resume-hint {{
    color: {TEXT_MUTED};
    width: 100%;
    margin-top: 1;
}}

ConfirmScreen {{
    align: center middle;
}}

ConfirmScreen #confirm-box {{
    width: 62;
    height: auto;
    padding: 1 2;
    background: {BG_PANEL};
    border: solid {ERROR};
}}

ConfirmScreen .confirm-title {{
    color: {ERROR_SOFT};
    text-style: bold;
    width: 100%;
}}

ConfirmScreen .confirm-detail {{
    color: {TEXT_MUTED};
    width: 100%;
    margin-bottom: 1;
}}

ConfirmScreen OptionList {{
    width: 100%;
    height: auto;
    background: {BG_PANEL};
    border: none;
    color: {TEXT};
}}

ConfirmScreen OptionList:focus {{
    border: none;
}}

ConfirmScreen OptionList > .option-list--option-highlighted,
ConfirmScreen OptionList:focus > .option-list--option-highlighted {{
    background: {LIME_MUTED};
    color: {TEXT};
    text-style: bold;
}}

ConfirmScreen .confirm-hint {{
    color: {TEXT_MUTED};
    width: 100%;
    margin-top: 1;
}}

BranchNameScreen {{
    align: center middle;
}}

BranchNameScreen #branch-box {{
    width: 62;
    height: auto;
    padding: 1 2;
    background: {BG_PANEL};
    border: solid {LIME};
}}

BranchNameScreen .branch-title {{
    color: {LIME};
    text-style: bold;
    width: 100%;
}}

BranchNameScreen Input {{
    margin: 1 0;
}}

BranchNameScreen OptionList {{
    width: 100%;
    height: auto;
    background: {BG_PANEL};
    border: none;
    color: {TEXT};
}}

BranchNameScreen OptionList:focus {{
    border: none;
}}

BranchNameScreen .branch-hint {{
    color: {TEXT_MUTED};
    width: 100%;
    margin-top: 1;
}}
"""
    + PROMPT_CSS
    + HOME_CSS
    + HISTORY_CSS
    + SETTINGS_CSS
)
