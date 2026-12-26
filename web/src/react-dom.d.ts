declare module "react-dom/client" {
  export function createRoot(node: Element): {
    render(content: React.ReactNode): void;
  };
}
