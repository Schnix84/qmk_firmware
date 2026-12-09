RGB_MATRIX_EFFECT(ALL_WHITE)
RGB_MATRIX_EFFECT(ALL_BLACK)

#ifdef RGB_MATRIX_CUSTOM_EFFECT_IMPLS
// Repainted every frame, so brightness changes apply at once and indicator
// overlays vanish by themselves when they stop drawing.
bool ALL_WHITE(effect_params_t *params) {
    const uint8_t v = rgb_matrix_config.hsv.v;
    rgb_matrix_set_color_all(v, v, v);
    return false;
}

bool ALL_BLACK(effect_params_t *params) {
    rgb_matrix_set_color_all(0, 0, 0);
    return false;
}
#endif // RGB_MATRIX_CUSTOM_EFFECT_IMPLS
