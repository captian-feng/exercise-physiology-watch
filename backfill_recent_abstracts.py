import json, sqlite3
ZH = {'43103400':'目的：描述世界级女子龙舟运动员高强度比赛后的急性代谢反应。结果：比赛后260种代谢物显著变化；次黄嘌呤、黄嘌呤和肌苷升高，提示ATP分解和核苷酸周转加速；肌酸和肌酐下降，反映磷酸肌酸系统参与；多巴胺升高而高香草酸下降。结论：高强度龙舟比赛诱导急性代谢重编程。','43103394':'目的：考察3分钟半场综合再热身协议对青年女子足球运动员表现的影响。结果：冲刺和反向跳均无显著组别交互作用，两组冲刺时间在热身后改善。结论：协议未显著改变表现，但在3分钟内可行。','43097397':'鼻内可卡因使炎热环境运动时核心体温升高更明显，削弱出汗和前臂血流，并增加心血管负荷；同时热应激感知被钝化，从而提高运动性热病风险。','43102266':'在大学羽毛球运动员中，多模态XGBoost模型可利用自主神经生理、睡眠、训练负荷、恢复和压力信息估计同日反向跳准备度；SRSS恢复、SRSS压力、训练课RPE负荷和lnRMSSD贡献最大，但预测关联不应解释为因果效应。','43092730':'超高速列车荷载下无砟轨道板加速度和轨下垫层荷载呈非单调响应，最大响应接近396 km/h；轨道板主要承受压缩和拉伸，砂浆层主要承受压缩和剪切。疲劳指标不能据此确定现场寿命。'}
db=sqlite3.connect('catalog.sqlite')
for p,z in ZH.items():
 r=db.execute('select id,data from articles where pmid=?',(p,)).fetchone()
 if r:
  d=json.loads(r[1]); d['abstract_zh']=z; db.execute('update articles set data=? where id=?',(json.dumps(d,ensure_ascii=False),r[0]))
db.commit(); print('updated',len(ZH))
