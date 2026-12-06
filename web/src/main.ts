// @contributor QiHao
import { createApp } from 'vue'
import App from './App.vue'
import { router } from './router'
import { applyPreferences } from './composables/usePreferences'
import './styles/main.css'

applyPreferences()
createApp(App).use(router).mount('#app')
