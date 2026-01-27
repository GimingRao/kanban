# 需求：
我想写一个比较简单的看板，可以看到每个代码仓库/每个人在每个月的日均代码提交行数。其中要进行一些筛选，比如说空行、注释行、文件移动会被过滤掉。

# 大概的技术思路：
选型用python吧，大概先写一个计算某个月数据的、计算某天数据的，然后有一个定时器每天查一次，还有对外暴露的接口查最近12个月的数据。
涉及到的仓库写在配置里面，你查gitlab的接口查到一个人就写到库里面
数据库使用postgre

# 数据源
从gitlab的sdk去查询,你可以使用context7这个mcp，或者可以使用playwright打开https://docs.gitlab.com/api/openapi/openapi_interactive/去找api