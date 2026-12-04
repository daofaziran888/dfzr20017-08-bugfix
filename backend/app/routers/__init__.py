"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from app.routers import annual_funding, business, resource

# annual_funding 提供 /api/annual_report/submit、/api/funding-corrections 等
# 显式路径，必须先于通用资源路由注册，避免被 /api/{module} 动态路由抢先。
ROUTERS = [annual_funding, business, resource]
