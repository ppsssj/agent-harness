import { Badge } from "./Badge";
import { Footer, Header, Plain } from "./Page";

export function App() {
  return (
    <main>
      <Header />
      <Footer />
      <Plain />
      <Badge label="live" />
    </main>
  );
}
