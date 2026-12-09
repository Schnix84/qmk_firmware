# Runtime remapping
VIA_ENABLE = yes

# RGB Matrix + custom effects from keymap/userspace
RGB_MATRIX_ENABLE = yes
RGB_MATRIX_CUSTOM_USER = yes

# Use encoder-map API
ENCODER_MAP_ENABLE = yes

# Smaller firmware via GCC Link-Time Optimization (LTO)
LTO_ENABLE = yes
# Herdr agent mode (number row status + Fn+digit jump)
SRC += herdr_keys.c
