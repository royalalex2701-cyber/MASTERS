# 上传到团队私有GitHub仓库

## 推荐方式

在GitHub创建私有仓库，将**本目录内的内容**作为仓库根目录。不要把整个“文献检索”项目或ZIP直接当成源码目录上传。未授权自动创建仓库或推送；本次只准备本地上传包。

推荐使用Git客户端配合Git LFS上传PDF、PNG和JPEG。项目已提供 `.gitattributes`，会将这些资产交给LFS，同时阻止冻结目录的文本被换行转换。其他源代码、JSON、Markdown和SVG使用普通Git。先确认团队账户有足够的LFS存储及下载额度。

安装Git与Git LFS后，可在本目录执行以下步骤。仓库地址需替换为你自己的私有仓库，不能直接复制占位符作为真实地址。

```text
git lfs install
git init
git add .
git lfs ls-files
git status
git commit -m "Add frozen PolyCryst page benchmark v1.0.0"
git branch -M main
git remote add origin <你的私有仓库地址>
git push -u origin main
```

提交前检查 `git lfs ls-files` 有PDF及页面图像，确认没有本地账户凭据或额外导出记录。打包目录自身不存在Git仓库，本次未执行以上变更。

## GitHub文件限制

GitHub浏览器上传限制单文件25 MiB；普通Git对超过50 MiB的文件提醒、超过100 MiB的文件拒绝。当前文件规模检查见 `validation/package_validation.json`。LFS适合管理反复版本化的二进制资产，但也受账户配额约束。规则依据：[GitHub大文件说明](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github)、[Git LFS说明](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-git-large-file-storage)。

如果决定不使用LFS，应在首次提交前移除 `.gitattributes` 的LFS过滤规则，再评估仓库增长；不要在没有LFS程序的环境里直接按LFS规则提交。修改打包规则后，本整理包的根级校验清单会变化，应保存原包并生成新的打包版本；标注版本无需因仅上传方式改变而更改。

## 团队下载后

```text
git clone <你的私有仓库地址>
git lfs pull
python -B tools/verify_package.py
```

没有拉取LFS实际资产时，本地可能只有指针文件，校验会失败。GitHub网页一般不执行交互/报告HTML；下载后本地打开 `index.html`。不要启用公开GitHub Pages。

## 权限与发布

只邀请有相应文献访问及团队授权的成员。仓库、备份、Release和分享链接均应保持私有。若未来公开，先逐项清理论文PDF、页面图像、摘录、缩略图图谱与标注内容的权利，不能简单把私有仓库切换为公开。
