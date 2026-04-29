# SRI Digital — Procesador de Compras ATS

## Estructura del proyecto

```
proyecto/
├── app.py
├── requirements.txt
├── Procfile
├── .gitignore
├── .env               ← solo en tu PC, NO subir a GitHub
└── templates/
    └── index.html
```

---

## Ejecutar en LOCAL (tu PC)

1. Crea el archivo `.env` con tu clave:
   ```
   GEMINI_API_KEY=tu_clave_aqui
   ```

2. Instala dependencias (solo la primera vez):
   ```bash
   pip install -r requirements.txt
   ```

3. Ejecuta:
   ```bash
   python app.py
   ```

4. Abre en el navegador: `http://127.0.0.1:5000`

---

## Publicar en Railway (acceso desde cualquier PC)

1. Sube el proyecto a GitHub:
   ```bash
   git init
   git add .
   git commit -m "primer commit"
   git branch -M main
   git remote add origin https://github.com/TU_USUARIO/TU_REPO.git
   git push -u origin main
   ```

2. Ve a **railway.app** → "New Project" → "Deploy from GitHub"

3. Selecciona tu repositorio

4. En Railway → pestaña **Variables** → agrega:
   ```
   GEMINI_API_KEY = tu_clave_aqui
   ```

5. Railway te entrega una URL pública automáticamente.
   Ej: `https://sri-digital.up.railway.app`

6. Esa URL funciona desde cualquier computadora, celular o navegador.

---

## Notas importantes

- El archivo `.env` NUNCA se sube a GitHub (está en `.gitignore`)
- La variable `GEMINI_API_KEY` se configura directamente en Railway
- Funciona igual en local y en producción sin cambiar nada del código
