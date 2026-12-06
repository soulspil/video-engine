"""Starter ManimCE scene template aligned with Tech Watchtower's #1C1F26 dark palette.

Usage (once .venv-manim is created on demand):
  python3 scripts/render_manim_clip.py scripts/manim_template_scene.py SignalWaveDemo \
    --out public/assets/manim_signal_demo.mp4 --layout zone2
"""

try:
    from manim import BLUE_C, WHITE, YELLOW, Axes, Create, FadeIn, Scene, Text, VGroup
except ImportError:  # pragma: no cover - optional P2 dependency
    Scene = object  # type: ignore[assignment,misc]

BG_PRIMARY = "#1C1F26"
ACCENT_BLUE = "#3B82F6"
ACCENT_YELLOW = "#FFD60A"


class SignalWaveDemo(Scene):  # type: ignore[misc]
    """Example continuous physics/signal wave animation with zero >=2.0s static holds."""

    def construct(self) -> None:
        self.camera.background_color = BG_PRIMARY
        axes = Axes(
            x_range=[0, 6.28, 1.57],
            y_range=[-1.5, 1.5, 0.5],
            x_length=7.2,
            y_length=4.5,
            tips=False,
        )
        wave = axes.plot(lambda x: __import__("math").sin(2 * x), color=ACCENT_BLUE)
        label = Text("连续动态信号演进", font_size=32, color=WHITE).next_to(axes, direction=[0, 1, 0])
        self.play(FadeIn(VGroup(axes, label)), run_time=0.6)
        self.play(Create(wave), run_time=1.8)
        self.wait(0.4)  # Keep every wait < 1.5s to stay well below qc_check.sh 2.0s freeze threshold
