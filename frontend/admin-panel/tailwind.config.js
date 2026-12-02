/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        brand: {
          50: '#f5f2ff',
          100: '#eee9ff',
          200: '#dcd4ff',
          500: '#6d4aff',
          600: '#5a38e6',
          700: '#4828cc',
        },
        surface: {
          ground: '#f6f5fa',
          card: '#ffffff',
          subtle: '#f8f7fb',
          border: '#eae8f1',
        },
        text: {
          primary: '#202033',
          secondary: '#77778b',
          muted: '#a2a0b0',
        },
        status: {
          success: '#159b72',
          danger: '#d95766',
        }
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'BlinkMacSystemFont', 'Segoe UI', 'Roboto', 'sans-serif'],
      },
      boxShadow: {
        card: '0 1px 3px 0 rgba(0, 0, 0, 0.04), 0 1px 2px -1px rgba(0, 0, 0, 0.04)',
      }
    },
  },
  plugins: [],
}
