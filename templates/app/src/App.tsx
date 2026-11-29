import { config } from "./config";

export default function App() {
  return (
    <main>
      <h1>{{name}}</h1>
      <p>Talking to {config.apiUrl}</p>
    </main>
  );
}
