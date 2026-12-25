# 第一次上传

1. 登录 GitHub，私信组长你的 **GitHub 用户名**。收到协作者邀请并接受后，重新打开仓库。
2. 从[首页分工表](README.md)进入自己的目录。第一次可以先点目录内的 `README.md`，通过铅笔图标补充进度。
3. 要传文件，回到该目录点 **Add file → Upload files**。只拖入需要提交的文件。网页上传时也要手动排除敏感文件，别把整个工作盘、交接压缩包或本地配置拖进去。
4. 核对路径和内容，填写这次改了什么。自己模块的小改可以直接提交到 `main`。涉及共用接口的改动建议新建分支，发起 Pull Request 让对接人先看。
5. 点 **Commit changes**，回到文件页确认新版本可见。把文件或提交链接发给对接人。只需下载时，从首页点 **Code → Download ZIP** 即可。

## 上传前检查

- 网页单文件上限为 25 MiB。较大的 APK、ONNX 可放在对应版本的 GitHub Release，并在模块 README 中写清版本、下载链接和校验值。模型要附类别顺序及输入输出说明。
- 不上传账号密码、云端密钥、令牌、真实设备 ID、私有地址、Wi-Fi 配置、签名文件、固件备份、原始人像和无权再发布的课程资料。配置文件只交占位模板。
- 大型数据集、训练缓存和原生权重按课程要求另行保留。只公开允许分享的成品与样例。
- 目录分工是协作约定。拿到写入权限后也只修改自己负责的文件，避免覆盖别人的改动。

## 进度怎么写

| 版本或日期 | 这次能做什么 | 怎样复现 | 验证环境与结果 | 还缺什么 |
| --- | --- | --- | --- | --- |
| 填写版本 | 写出具体入口 | 给出命令或操作 | 标明模拟、真机或实车 | 需要哪一组配合 |

GitHub 参考 · [上传文件](https://docs.github.com/en/repositories/working-with-files/managing-files/adding-a-file-to-a-repository) · [管理发布版本](https://docs.github.com/en/repositories/releasing-projects-on-github/managing-releases-in-a-repository)
