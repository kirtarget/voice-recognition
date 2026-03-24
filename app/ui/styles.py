# macOS-inspired dark palette
BG_DARK = "#1C1C1E"
BG_SECONDARY = "#2C2C2E"

TEXT_PRIMARY = "#FFFFFF"
TEXT_DIM = "#48484A"          # used for incoming words before fade-in completes

ACCENT_BLUE = "#007AFF"
ACCENT_GREEN = "#30D158"
ACCENT_RED = "#FF453A"
ACCENT_GRAY = "#48484A"       # fade-in / initial frame

# Orb window
ORB_SIZE = 72                 # window width and height (square)
ORB_RADIUS = 36               # half of ORB_SIZE — outer glow ring radius
ORB_INNER_RADIUS = 24         # main circle radius
ORB_PING_MAX_R = 34           # max radius of expanding ping rings
ORB_PULSE_AMP = 2             # breathing amplitude in pixels
ORB_PULSE_SPEED = 0.16        # radians per tick (~2s period at 50ms/tick)

# Glow rings — listed outermost first, parallel lists (radius, fill alpha)
ORB_GLOW_RADII  = [36, 34, 32, 30, 28, 26]   # outer → inner
ORB_GLOW_ALPHAS = [0.04, 0.07, 0.11, 0.16, 0.22, 0.30]  # opacity vs accent color

# Bubble
BUBBLE_RADIUS = 14
BUBBLE_PAD_X = 14
BUBBLE_PAD_Y = 10
BUBBLE_GAP = 10               # gap between bubble bottom and orb top
BUBBLE_MIN_W = 200
BUBBLE_MAX_W = 480

# Typography
FONT_FAMILY = "SF Pro Display"
FONT_FAMILY_FALLBACK = "Segoe UI Variable"
FONT_FAMILY_FALLBACK2 = "Segoe UI"
FONT_SIZE_NORMAL = 14

# Animation
FADE_STEPS = 12
FADE_INTERVAL_MS = 12          # ~80fps fade
WAVE_INTERVAL_MS = 50          # orb dot animation tick
WORD_FADE_STEPS = 4            # per-word color lerp steps
WORD_FADE_INTERVAL_MS = 12     # word fade (~48ms total per word)

# Settings window compat
FONT_SIZE_TITLE = 18           # title font size
FONT_SIZE_SMALL = 11           # small button/label font size
BG_TERTIARY = "#1C1C1E"        # tertiary background for buttons (slightly darker than BG_SECONDARY)
TEXT_SECONDARY = "#8E8E93"     # secondary text color for labels
