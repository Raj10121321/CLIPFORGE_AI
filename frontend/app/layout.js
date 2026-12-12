import './styles.css';
import './options.css';

export const metadata = { title: 'ClipForge AI', description: 'Turn authorized videos into short clips' };

export default function RootLayout({ children }) {
  return <html lang="en"><body>{children}</body></html>;
}
