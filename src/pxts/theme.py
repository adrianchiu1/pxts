"""pxts theme module: shared visual theme for plotly and matplotlib backends.

Apply the pxts finance-themed, colorblind-accessible palette and consistent
styling to both backends. Called once at pxts import time via apply_theme().

Color palette source: Wong, B. (2011). Points of view: Color blindness.
Nature Methods, 8(6), 441. doi:10.1038/nmeth.1618
Okabe-Ito/Wong 8-color palette — verified for deuteranopia and protanopia.
Blue leads per finance convention (Bloomberg/TradingView primary series color).
"""

# ---------------------------------------------------------------------------
# Color palette constants
# ---------------------------------------------------------------------------

# FT data visualization palette (default).
# Source: FT Visual Vocabulary / o-colors.
FT_COLORS: list = [
    "#0F5499",  # Oxford (dark blue) — primary series
    "#EB5E8D",  # Candy (pink)
    "#00A0AF",  # Teal
    "#FF764D",  # Mandarin (orange)
    "#990F3D",  # Claret (dark red)
    "#96CC28",  # Wasabi (green)
]

# Okabe-Ito colorblind-safe palette (alternative).
# Source: Wong (2011) Nature Methods 8(6):441, doi:10.1038/nmeth.1618
# All 7 colors are distinguishable for deuteranopia and protanopia.
OKABE_ITO_COLORS: list = [
    "#0072B2",  # Blue
    "#D55E00",  # Vermillion
    "#56B4E9",  # Sky Blue
    "#009E73",  # Bluish Green
    "#E69F00",  # Orange
    "#CC79A7",  # Reddish Purple
    "#000000",  # Black
]

# Default palette — FT style.
pxts_COLORS: list = list(FT_COLORS)

# Price/position chart colours (posplot). All drawn from the FT palette.
# Blue vs claret separates under red-green colour blindness, unlike green/red.
UP_COLOR: str = FT_COLORS[0]        # Oxford — price line, up candles
DOWN_COLOR: str = FT_COLORS[4]      # Claret — down candles, short exposure, sells
POSITION_COLOR: str = FT_COLORS[2]  # Teal — long exposure, buys
# Diverging scale for the exposure strip: short, flat, long.
STRIP_SHORT_COLOR: str = DOWN_COLOR
STRIP_FLAT_COLOR: str = "#E6E7EA"
STRIP_LONG_COLOR: str = "#007A86"

# Fallback: plotly's built-in qualitative.Safe palette (24 colors, colorblind-friendly).
# Used when series count exceeds len(pxts_COLORS).
FALLBACK_PALETTE_NAME: str = "Safe"  # pc.qualitative.Safe

# Grid and background
BACKGROUND_COLOR: str = "#FFFFFF"  # White background
GRID_COLOR: str = "#E5E5E5"        # Subtle gray gridlines
GRID_ALPHA: float = 0.6

# FT-style constants
FT_FONT_COLOR: str = "#33302E"     # Warm dark charcoal (Financial Times style)
ACCENT_LINE_WIDTH: float = 3.0     # Top accent line thickness

# Dark theme colors (used when theme='dark' is passed to tsplot/tsplot_dual)
DARK_BACKGROUND_COLOR: str = "#1a1a2e"    # Deep navy background
DARK_PLOT_COLOR: str = "#16213e"          # Slightly lighter navy for plot area
DARK_GRID_COLOR: str = "#2d2d5a"          # Muted purple-navy grid
DARK_FONT_COLOR: str = "#e0e0e0"          # Light gray text for readability

# Font — Outfit from Google Fonts; degrades to Helvetica/Arial.
DEFAULT_FONT_SIZE: int = 14
FONT_FAMILY: str = "Outfit, Helvetica Neue, Helvetica, Arial, sans-serif"
OUTFIT_FONT_URL: str = "https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;600;700&display=swap"

# Chart dimension defaults (300px tall, 1.5 aspect ratio → 450px wide)
DEFAULT_CHART_WIDTH: int = 450
DEFAULT_ASPECT_RATIO: float = 1.5

# Accent line: short bar at top-left (pixels)
ACCENT_LINE_LENGTH: int = 60

# Master spacing constant (px): used for all chrome element offsets —
# horizontal distance from figure left to accent line / title / source,
# and can anchor vertical gaps for consistency.
MASTER_SPACING_PX: int = 10


# ---------------------------------------------------------------------------
# MCM house chart style (mcm_plot, mcm_ohlcplot, mcm_barplot, ...)
# ---------------------------------------------------------------------------
# Values come from the house chart specification and are not meant to be
# restyled. Charts are light mode only.

# Series palette, in default order. Families: blues c1/c5/c7, warm c2/c6/c4,
# neutrals c3/c8. c4, c7 and c8 are faint as thin lines; prefer them for
# columns, areas and secondary series.
MCM_COLORS: list = [
    "#0545B3",  # c1 blue
    "#D73027",  # c2 warm
    "#000000",  # c3 neutral
    "#FDAE61",  # c4 warm
    "#74ADD1",  # c5 blue
    "#F46D43",  # c6 warm
    "#ABD9E9",  # c7 blue
    "#C2C9CB",  # c8 neutral
]
MCM_CHART_BG: str = "#FFFFFF"
MCM_CHART_INK: str = "#000000"        # titles, tick labels, ticks, source, zero line
MCM_RECESSION_COLOR: str = "#CECEE8"  # always drawn at 50% opacity
MCM_UP_COLOR: str = "#1A9850"         # candlestick up: derived, not house-specified
MCM_DOWN_COLOR: str = "#D73027"       # candlestick down (= c2)
MCM_TOOLTIP_BG: str = "#23201A"
MCM_TOOLTIP_INK: str = "#F7F4EC"
MCM_FONT_FAMILY: str = 'Arial, "Liberation Sans", Helvetica, sans-serif'

# Fixed design canvases in px (96 px = 1 inch). Title, subtitle, source and
# notes sit inside the canvas, so the aspect ratio is that of the whole chart.
MCM_CANVAS: dict = {"standard": (480, 278), "narrow": (371, 278), "tall": (480, 480)}
MCM_MAX_SCALE: float = 1.5            # charts scale uniformly, to at most 1.5x design width
MCM_TYPE: dict = {"title": 17, "subtitle": 12, "axis": 12, "source": 11}   # px
MCM_LINE_LIMITS: dict = {"title": 2, "subtitle": 1, "footer": 2}
MCM_LABEL_CONTRAST: float = 3.0       # text in a series colour is darkened to this contrast on white
MCM_HOUSE_SOURCE: str = "GIC Calculations"   # every source line ends with this


# ---------------------------------------------------------------------------
# Backend-specific theme application
# ---------------------------------------------------------------------------

def _load_outfit_font() -> None:
    """Load the Outfit Google Font for use in notebooks and matplotlib.

    In Jupyter: injects a <style> tag with @import for the font.
    For matplotlib: downloads the .ttf and registers it with font_manager.
    Silently skips on any failure (network, permissions, etc.).
    """
    # Jupyter / IPython — inject CSS @import
    try:
        from IPython.display import display, HTML
        display(HTML(
            f'<style>@import url("{OUTFIT_FONT_URL}");</style>'
        ))
    except Exception:
        pass

    # matplotlib — download and register the font
    try:
        import matplotlib.font_manager as fm
        from pathlib import Path
        import urllib.request
        import tempfile

        # Check if Outfit is already registered
        available = {f.name for f in fm.fontManager.ttflist}
        if "Outfit" in available:
            return

        # Download a single weight (400 regular) .ttf from Google Fonts
        ttf_url = "https://fonts.gstatic.com/s/outfit/v11/QGYyz_MVcBeNP4NjuGObqx1XmO1I4e.ttf"
        font_dir = Path(tempfile.gettempdir()) / "pxts_fonts"
        font_dir.mkdir(exist_ok=True)
        font_path = font_dir / "Outfit-Regular.ttf"
        if not font_path.exists():
            urllib.request.urlretrieve(ttf_url, font_path)
        fm.fontManager.addfont(str(font_path))
    except Exception:
        pass


def _apply_plotly_theme() -> None:
    """Register and set the pxts plotly template as the session default."""
    try:
        import plotly.graph_objects as go
        import plotly.io as pio
        import plotly.colors as pc

        # Build combined colorway: pxts_colors + Safe fallback (deduplicated).
        safe_fallback = pc.qualitative.Safe  # List of hex strings
        combined_colorway = pxts_COLORS + [
            c for c in safe_fallback if c not in pxts_COLORS
        ]

        template = go.layout.Template(
            layout=go.Layout(
                paper_bgcolor=BACKGROUND_COLOR,
                plot_bgcolor=BACKGROUND_COLOR,
                colorway=combined_colorway,
                font=dict(family=FONT_FAMILY, size=DEFAULT_FONT_SIZE,
                          color=FT_FONT_COLOR),
                xaxis=dict(
                    showgrid=False,
                    zeroline=False,
                ),
                yaxis=dict(
                    showgrid=True,
                    gridcolor=GRID_COLOR,
                    zeroline=False,
                ),
                legend=dict(
                    orientation="h",
                    bgcolor="rgba(0,0,0,0)",
                    xanchor="left",
                    x=0,
                ),
                showlegend=True,
                margin=dict(l=60, r=40, t=50, b=50),
                autosize=True,
            )
        )

        pio.templates["pxts"] = template
        pio.templates.default = "pxts"

    except ImportError:
        pass  # plotly not installed; silently skip — backend module handles warning


def _apply_matplotlib_theme() -> None:
    """Apply the pxts visual theme to matplotlib via rcParams.update()."""
    try:
        import matplotlib.pyplot as plt
        from cycler import cycler

        plt.rcParams.update({
            # Color cycle — FT palette, aligned with Plotly colorway
            "axes.prop_cycle":  cycler(color=pxts_COLORS),
        })

        # Apply date.converter rcParam inside its own try/except KeyError.
        # This key may not exist on matplotlib < ~3.7 (Pitfall 3 in RESEARCH.md).
        try:
            plt.rcParams["date.converter"] = "concise"
        except KeyError:
            pass  # matplotlib < ~3.7; plot functions apply per-axes formatter instead

    except ImportError:
        pass  # matplotlib not installed; silently skip


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def apply_theme() -> None:
    """Apply the pxts visual theme to all available backends.

    Called once at pxts import time. Safe to call multiple times (idempotent).
    Silently skips backends that are not installed.

    Applies:
    - plotly: registers pio.templates['pxts'] and sets it as pio.templates.default
    - matplotlib: updates rcParams (white background, gray grid, pxts color cycle)

    Note: figure.figsize is NOT set — matplotlib is window-responsive per user decision.
    """
    _load_outfit_font()
    _apply_plotly_theme()
    _apply_matplotlib_theme()
