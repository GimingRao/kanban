# GitLab Hook 迁移结果汇总

## 一、成功处理

### 1. 已成功替换旧 hook 为新 hook
> 这些仓库原来存在旧 hook，执行后已变成 `new_hook_exists`

- `http://172.16.0.9:30000/comm-plat/handle-data`
- `http://172.16.0.9:30000/comm-plat/iot-platform`
- `http://172.16.0.9:30000/comm-plat/online`
- `http://172.16.0.9:30000/comm-plat/ronds-gateway`
- `http://172.16.0.9:30000/comm-plat/ronds.supercare.backend`
- `http://172.16.0.13:30000/kevin/rh8000`
- `http://172.16.0.8:30000/wangxian2/ronds.metadata`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_products/cbb/framemodules/edgeframe_station`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_products/project/rh2000_power`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_products/project/wless_stable_mpu`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_products/project/wless_stable_sensor`
- `http://172.16.0.9:30000/softfrontend/3dmap`
- `http://172.16.0.9:30000/softfrontend/ronds-biz-web`

---

### 2. 已经是新 hook，无需修改
> 这些仓库当前已是 `new_hook_exists`

- `http://172.16.0.13:30000/embeded/sandboxes/qjy/mpu`
- `http://172.16.0.13:30000/embeded/sandboxes/yang.xu/830/mpu/rk3576`
- `http://172.16.0.13:30000/embeded/sandboxes/yang.xu/880/mpu/rk3588`
- `http://172.16.0.9:30000/ronds.supercare/ronds.supercare.backend`
- `http://172.16.0.9:30000/taurus/ronds.taurus`

> 说明：上面有几项在本轮里既经历了“替换成功”，之后再次检查时也表现为“已经是新 hook”，这里保留最终状态方便对照。

---

## 二、失败项

### 1. 未找到匹配仓库的 token
> 原因：gateway 配置没有命中该仓库的 `web_url` / `web_url_pattern`，且未显式传 `--token`

- `http://172.16.0.13:30000/chenpeng/rh9000v3`
- `http://172.16.0.13:30000/embeded/platform/EAP_OS`
- `http://172.16.0.9:30000/comm-plat/iot-platform-taurus`
- `http://172.16.0.9:30000/comm-plat/signal`
- `http://172.16.0.9:30000/liukuixiang/CodeReview`
- `http://172.16.0.9:30000/liukuixiang/workorderregistrationguide`
- `http://172.16.0.9:30000/mengyuan/alg_test_fastapi_services`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/ai-edge-rknn`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/ai-edge-rknn-rh880`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/ai-robot-edge`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/algo-belt-camera-host`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/algo-gpt-server`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/algo-inspect-robot-host`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/algo_multi_functional_service`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/belt_slip_monitor`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/belt_tear_monitor`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/belt_thermal_monitor`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/blanking_port_stuck_monitor`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/cogniflow`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/core_api`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/core_api_intelligent_belt`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/coveralls_classify_monitor`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/ctype_meter_monitor`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/digital_meter_monitor`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/fastapi_services`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/fire_smoke_monitor`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/foreign_material_monitor`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/general_module`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/general_thermal_monitor`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/helmet_free_monitor`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/insightforge`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/inspection_automation`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/knob_switch_monitor`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/liquid_leak`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/liquid_leak_monitor`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/liquid_meter`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/material_mismatch_monitor`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/person_fall_monitor`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/person_invade_monitor`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/pilot_lamp_monitor`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/poseidon`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/roller_rotation_monitor`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/round_meter_monitor`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/server`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/start_stop_status_monitor`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_dev/ai_algorithm_repository/utils`
- `http://172.16.0.9:30000/ronds/phm/ronds.phm.ai.engine`
- `http://172.16.0.9:30000/wangguang/ultrasound_algo`
- `http://172.16.0.9:30000/wangyifei/auto_register_server`
- `https://gitee.com/yilezhu_admin/scanning-tool`

---

### 2. 401 Unauthorized
> 原因：token 找到了，但无权访问该仓库，或者 token 已失效

- `http://172.16.0.13:30000/embeded/online/rh9000/rh9000v3`

---

### 3. 403 Forbidden（连 hook 列表都拿不到）
> 原因：token 对该仓库的 hook 资源本身没有访问权限，连“查看 hooks”都不行

- `http://172.16.0.13:30000/embeded/sandboxes/shenkun/rh1200v1.4`
- `http://172.16.0.9:30000/epm1.0/ronds.dataexport.tool`
- `http://172.16.0.9:30000/ieam/framework`
- `http://172.16.0.9:30000/ieam/ieam10`
- `http://172.16.0.9:30000/os/ronds-os-frontend`
- `http://172.16.0.9:30000/os/ronds.os.kernel`
- `http://172.16.0.9:30000/ronds.supercare/Ronds.SuperCare.Tool.DataTransmission`
- `http://172.16.0.9:30000/taurus/ronds-web`
- `http://172.16.0.9:30000/yinrenjie/lowcode-engine`

---

### 4. 403 insufficient_scope（替换旧 hook 失败）
> 原因：token 能访问项目，也通常能读到旧 hook，但没有修改 hook 的权限

#### 172.16.0.13
- `http://172.16.0.13:30000/embeded/sandboxes/cr/base`
- `http://172.16.0.13:30000/embeded/sandboxes/guxuefeng/rh560a_new/base`
- `http://172.16.0.13:30000/embeded/sandboxes/huai.wang/rh-580-mcu`
- `http://172.16.0.13:30000/embeded/sandboxes/liutianhao/ap5`
- `http://172.16.0.13:30000/embeded/sandboxes/liyanqing/hc32f460`
- `http://172.16.0.13:30000/embeded/sandboxes/qjy/mcu`
- `http://172.16.0.13:30000/embeded/sandboxes/shangjuanyong/EAP_OS`
- `http://172.16.0.13:30000/embeded/sandboxes/shangjuanyong/robots5/mcu`
- `http://172.16.0.13:30000/embeded/sandboxes/shangjuanyong/robots5/mpu`
- `http://172.16.0.13:30000/embeded/sandboxes/shangjuanyong/rondsrobot/rh830/mg13`
- `http://172.16.0.13:30000/embeded/sandboxes/shangjuanyong/rondsrobot/rh830/rk3576`
- `http://172.16.0.13:30000/embeded/sandboxes/shangjuanyong/rondsrobot/rh880/mg13`
- `http://172.16.0.13:30000/embeded/sandboxes/shangjuanyong/rondsrobot/rh880/rk3588`
- `http://172.16.0.13:30000/embeded/sandboxes/siwei.chen/EAP_NonOS`
- `http://172.16.0.13:30000/embeded/sandboxes/wzc/rw608`
- `http://172.16.0.13:30000/embeded/sandboxes/xsh/linde_mpu/stable`
- `http://172.16.0.13:30000/embeded/sandboxes/xsh/linde/stable`
- `http://172.16.0.13:30000/embeded/wireless/station/rh570/formal/zigbee/mcu/stable`
- `http://172.16.0.13:30000/Feifan/rh9000v3`
- `http://172.16.0.13:30000/liuth/rh850-ap5`
- `http://172.16.0.13:30000/Zhangyifang/rh9000v3`

#### 172.16.0.9
- `http://172.16.0.9:30000/agent/iot-agent`
- `http://172.16.0.9:30000/frontend/ronds-graph-chart`
- `http://172.16.0.9:30000/Jackie/ronds-knowbase`
- `http://172.16.0.9:30000/qa/rh9000v3_wfj`
- `http://172.16.0.9:30000/qa/sc_iom_api_test_new`
- `http://172.16.0.9:30000/qa/software_platform_autotest`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_products/algo_tools/Algorithm_Dev_Tools`
- `http://172.16.0.9:30000/ronds_algorithm_collection/algorithm_products/support/support_software`
- `http://172.16.0.9:30000/ronds/algorithm/ronds.rulebase.dev`
- `http://172.16.0.9:30000/ronds.app/saas`
- `http://172.16.0.9:30000/ronds.app/sc-app-rn`
- `http://172.16.0.9:30000/ronds.app/VestaBFF`
- `http://172.16.0.9:30000/ronds.app/Vesta_Flutter`
- `http://172.16.0.9:30000/ronds.app/vesta_flutter_libs`
- `http://172.16.0.9:30000/ronds.app/vesta-h5-react`
- `http://172.16.0.9:30000/ronds/bigdata/metrictrack`
- `http://172.16.0.9:30000/ronds/phm/Ronds.Docker.Deploy`
- `http://172.16.0.9:30000/ronds/phm/ronds.phm.api`
- `http://172.16.0.9:30000/ronds/phm/Ronds.Phm.Calcplatform`
- `http://172.16.0.9:30000/ronds/phm/Ronds.Phm.Server`
- `http://172.16.0.9:30000/ronds/phm/Ronds.Phm.Spark.Executor`
- `http://172.16.0.9:30000/ronds/phm/Ronds.Phm.Web`
- `http://172.16.0.9:30000/ronds.supercare/Ronds.SuperCare.Backend.Plugin`
- `http://172.16.0.9:30000/SoftwareProductDevelopmentTeam/ronds-saas-web`

---

### 5. 403 insufficient_scope（创建新 hook 失败）
> 原因：仓库里没有旧/新目标 hook，脚本尝试创建新 hook，但 token 没有创建 hook 的权限

- `http://172.16.0.13:30000/embeded/sandboxes/zhangyifang/rh9000v3`
- `http://172.16.0.9:30000/ronds.app/sc-frontend-industry`

---

### 6. 404 Project Not Found
> 原因：GitLab 中项目不存在，或者 URL / 项目路径不一致

- `http://172.16.0.13:30000/ztz33/rh-9000-v-3-app-ztz`

---

## 三、备注

以下仓库不是失败，但已经存在新 hook，且脚本未做修改：
- `http://172.16.0.13:30000/embeded/sandboxes/qjy/mpu`
- `http://172.16.0.13:30000/embeded/sandboxes/yang.xu/830/mpu/rk3576`
- `http://172.16.0.13:30000/embeded/sandboxes/yang.xu/880/mpu/rk3588`
- `http://172.16.0.9:30000/ronds.supercare/ronds.supercare.backend`
- `http://172.16.0.9:30000/taurus/ronds.taurus`

其中部分仓库的 `enable_ssl_verification=true`，和目标配置不完全一致，但脚本当前仍视为 `new_hook_exists`，不会修改。
