# Vídeo de Recall (HyperFrames)

Composición HTML del vídeo de 88 s (1920×1080) para el pitch y como respaldo. Se renderiza con `hyperframes@0.9.40` (versión fijada).

```bash
cd docs/video/hyperframes
npx --yes hyperframes@0.9.40 check     # lint + validación en Chrome
npx --yes hyperframes@0.9.40 render -o ../recall-hyperframes.mp4
```

- `index.html`: la composición (escenas, textos y animación GSAP). Colores de `frontend/src/styles/tokens.css` (tema oscuro).
- `assets/`: enlaces simbólicos a las capturas reales de `docs/img/` (HyperFrames no admite rutas `../` fuera del proyecto).
- Las cifras de la escena de resultados salen de `benchmark/results/20261128T180457498284Z.md`, la corrida secundaria de 10 casos (empate al 100 %); la principal es la de 25 casos, `benchmark/results/20261128T184103682550Z.md`. Si cambia la corrida, actualízalas a mano.
- El vídeo no tiene audio: el presentador lo narra.
