/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        ces: {
          green: '#1B6B3A',
          greenDark: '#134E2A',
          greenLight: '#E8F5EE',
          amber: '#F5A623',
          amberDark: '#D98B0F',
          amberLight: '#FEF6E6',
          yellow: '#FDE047',
        },
      },
      fontFamily: {
        sans: ['"Plus Jakarta Sans"', 'Inter', 'system-ui', '-apple-system', 'sans-serif'],
      },
    },
  },
  plugins: [],
};
