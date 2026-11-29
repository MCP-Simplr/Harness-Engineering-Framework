// The only file that reads import.meta.env. Every key here is listed in .env.example.
// Vite copies VITE_* values into the browser bundle, so never put a secret here.
export const config = {
  apiUrl: import.meta.env.VITE_API_URL ?? "http://localhost:8000",
};
