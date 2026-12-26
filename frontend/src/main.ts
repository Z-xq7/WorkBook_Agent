import "element-plus/theme-chalk/base.css";
import "element-plus/theme-chalk/el-button.css";
import { createPinia } from "pinia";
import { createApp } from "vue";

import App from "./App.vue";
import { createAppRouter } from "./router";
import "./styles/base.css";
import "./styles/redesign.css";

const app = createApp(App);
app.use(createPinia());
app.use(createAppRouter());
app.mount("#app");
