# demo

Material para que la demo de 3 minutos funcione **con o sin internet**. Guion: [docs/07-guion-demo.md](../docs/07-guion-demo.md). Plan B: [docs/10-riesgos.md](../docs/10-riesgos.md).

```
fixtures/
├── demo.db            semilla de la demo (usuario, Ana, Sofía, Atlas; 6 commits)  ← se genera a las 13:00–13:40
├── episodes/          episodios de cada paso (mudanza, sesión mala, email + web del ataque)
└── llm-cache/         respuestas LLM grabadas (modo record) para el modo replay
scripts/
├── reset.sh           restaura demo.db
├── offline.sh         reinicia la API en modo replay
├── attack.sh          lanza el ataque por REST
└── healthcheck.sh     API + MCP + modo LLM + latencia → OK/FAIL
```

**No tocar `fixtures/` sin avisar a D.** Si cambia un prompt o un episodio, hay que volver a grabar el caché (`RECALL_LLM_MODE=record`) y probar el modo replay sin wifi.
