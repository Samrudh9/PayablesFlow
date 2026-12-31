# PayablesFlow Frontend

React + TypeScript + Vite dashboard for the PayablesFlow backend.

```bash
npm install
cp .env.example .env   # optional locally; set VITE_API_BASE_URL for deployed backend
npm run dev            # http://localhost:5173, proxies /api to http://127.0.0.1:8000
npm run build          # TypeScript check + production build
npm run lint           # oxlint
npx playwright test    # end-to-end tests (starts backend on 8000 and frontend on 5173)
```

Authentication: the app checks `GET /api/auth/me` on load, shows a login screen when unauthenticated, and sends `credentials: 'include'` on API requests so the backend's HttpOnly `pf_session` cookie is used. The cookie is never accessed from JavaScript. Use the **Sign out** button in the sidebar to end the session.

The frontend only uses the REST API. It never stores or uses `MCP_BEARER_TOKEN`, `SESSION_SECRET`, `DEMO_USER_PASSWORD`, or any backend secret. Only `VITE_API_BASE_URL` belongs in frontend environment variables.

Production deployment steps are in [../RENDER_DEPLOYMENT.md](../RENDER_DEPLOYMENT.md).
