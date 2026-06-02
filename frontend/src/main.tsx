import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import { ConfigProvider, theme } from 'antd'
import zhCN from 'antd/locale/zh_CN'
import App from './App'
import './assets/global.css'

function Root() {
  const [darkMode, setDarkMode] = React.useState(
    localStorage.getItem('dark_mode') === 'true'
  )

  React.useEffect(() => {
    const handler = () => {
      setDarkMode(localStorage.getItem('dark_mode') === 'true')
    }
    window.addEventListener('storage', handler)
    window.addEventListener('dark-mode-change', handler)
    return () => {
      window.removeEventListener('storage', handler)
      window.removeEventListener('dark-mode-change', handler)
    }
  }, [])

  React.useEffect(() => {
    document.documentElement.setAttribute(
      'data-theme',
      darkMode ? 'dark' : 'light'
    )
  }, [darkMode])

  return (
    <ConfigProvider
      locale={zhCN}
      theme={{
        algorithm: darkMode ? theme.darkAlgorithm : theme.defaultAlgorithm,
        token: {
          colorPrimary: '#4f46e5',
          borderRadius: 8,
          fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif',
        },
      }}
    >
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </ConfigProvider>
  )
}

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <Root />
  </React.StrictMode>,
)
