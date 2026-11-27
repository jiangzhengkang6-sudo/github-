"""Synthetic demonstration data; no live credentials or remote repository."""


def demo_files():
    return {
        "README.md": "# Checkout Kit\n订单服务原型。\n\n## 安装\nnpm install\n\n## 启动\nnpm run dev\n",
        "package.json": '{"name":"checkout-kit","scripts":{"dev":"set NODE_ENV=development&& node src/server.js"},"dependencies":{"express":"^4.21.0"}}',
        "scripts/start.ps1": 'Set-Location "C:\\Users\\developer\\checkout-kit"\nnpm run dev\n',
        "src/server.js": 'const exportDir = "/Users/developer/exports";\nconst apiKey = "' + "sk-" + "SYNTHETIC0123456789NOTAREALKEY" + '";\n',
        ".env": "PORT=3000\nMODE=development\n",
        ".env.example": "PORT=3000\nAPI_KEY=your_api_key\n",
    }
