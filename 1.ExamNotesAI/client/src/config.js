const defaultServerUrl = import.meta.env.DEV
  ? "http://localhost:8001"
  : "https://aiexamnotesserver-aine.onrender.com"

export const serverUrl = import.meta.env.VITE_SERVER_URL || defaultServerUrl
