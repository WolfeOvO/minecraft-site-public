"""History-aware default media proposals, preserving exact source identifiers."""
import re

def numeric(token):
    if not re.fullmatch(r'\d+(?:\.\d+){1,5}',token):return None
    parts=tuple(int(x) for x in token.split('.'));return parts+(0,)*(6-len(parts))

def item(filename,caption,history,role='in_game_wordmark',confidence='history_interval'):
    return {'file':'File:'+filename,'caption':caption,'history_indices':history,'role':role,'confidence':confidence}

def select(dev,record):
    """Never strip annotations or choose modern defaults for unknown history."""
    token=str(record.get('v') or '');channel=record.get('channel');typ=record.get('type')
    out={'wordmarks':[],'app_icons':[],'unresolved':[]}
    if dev in {'android','ios','windows'} and token.startswith('1.26.'):
        # Package/source ids are not release names; use explicit same-platform proof only.
        proof=((record.get('meta') or {}).get('wiki_repair') or {}).get('evidence') or {}
        target=proof.get('release_name') or proof.get('key')
        if proof.get('platform')==dev and proof.get('rawVersion')==token and isinstance(target,str) and target.startswith('26.') and proof.get('evidence'):
            token=target
        else:
            out['unresolved'].append('source_prefix_without_explicit_release_identity');return out
    # The shared beta/preview version number does not make Android a Preview app.
    if dev=='android' and channel=='preview':channel='beta'
    def word(name,caption,indices):out['wordmarks'].append(item(name,caption,indices))
    def icon(name,caption,indices,confidence='history_interval'):
        out['app_icons'].append(item(name,caption,indices,'app_icon',confidence))
    if dev=='java':
        special={'1.RV-Pre1':('Trendy_Update.png','时尚更新'),'24w14potato':('Minecraft Poisonous Potato Logo.png','毒马铃薯更新'),'25w14craftmine':('Craftmine Logo.png','Craftmine 更新'),'26w14a':('Herdcraft Logo.png','游牧世界更新')}
        if token in special:
            file,caption=special[token];word(file,caption,[]);out['wordmarks'][-1]['confidence']='exact_gallery_version_link';out['unresolved'].append('special_application_icon_unverified');return out
        # Old-alpha is a manifest category also assigned to Classic/Infdev;
        # only explicit a/b version identifiers establish those actual stages.
        if typ=='old_alpha' and re.fullmatch(r'a\d+(?:\.\d+){1,3}(?:_\d+)?[a-z]?',token):
            if token=='a1.0.13_01':
                out['unresolved']+=['alpha_1_0_13_01_original_vs_reupload_variant_unverified','historical_java_application_icon_unverified'];return out
            nums=tuple(int(x) for x in re.findall(r'\d+',token))
            if nums[:3]>=(1,2,0):word('Java Edition logo 6.png','Alpha 1.2 / 早期 Beta',[9])
            elif nums[:3]>=(1,0,15):word('Java Edition logo 5.png','Alpha 1.0.15 起',[8])
            elif nums[:3]>=(1,0,14):word('Java Edition logo 4.png','Alpha 1.0.14',[7])
            elif nums[:3]>=(1,0,4):word('Java Edition logo 2.png','Alpha 1.0.4 起',[5])
            else:out['unresolved'].append('earlier_alpha_wordmark_unverified')
            out['unresolved'].append('historical_java_application_icon_unverified')
            return out
        if typ=='old_beta' and re.fullmatch(r'b\d+(?:\.\d+){1,3}(?:_\d+)?[a-z]?',token):
            nums=tuple(int(x) for x in re.findall(r'\d+',token))
            if nums[:2]>=(1,8):word('Java Edition logo 8.png','Beta 1.8 起',[13])
            elif nums[:2]>=(1,4):word('Java Edition logo 7.png','Beta 1.4 起',[12])
            else:word('Java Edition logo 6.png','Alpha 1.2 / 早期 Beta',[9,12])
            out['unresolved'].append('historical_java_application_icon_unverified');return out
        if channel=='old' or token.startswith(('rd-','c','inf-','in-')):
            out['unresolved']+=['exact_preclassic_classic_infdev_wordmark_unverified','historical_java_application_icon_unverified'];return out
        # Explicit release family/suffix: 1.7.10 maintenance branch and 1.8
        # snapshots do not follow a single global release-date switch.
        match=re.fullmatch(r'(\d+)\.(\d+)(?:\.(\d+))?(?:(?:-pre-?| Pre-Release )\d+|(?:-rc-?| Release Candidate )\d+|-snapshot-\d+)?',token)
        if match:
            first,second,patchno=int(match[1]),int(match[2]),int(match[3] or 0)
            if first>=26 or (first==1 and second>=20):word('Java Edition logo 13.png','Java 1.20 起',[21])
            elif first==1 and second>=16:word('Java Edition logo 12.png','Java 1.16–1.19',[19])
            elif first==1 and (second>=13 or (second==12 and patchno>=2)):word('Java Edition logo 11.png','Java 1.12.2–1.15',[18])
            elif first==1 and second==7 and patchno>=10:word('Java Edition logo 9.png','Java 1.7.10 分支',[16])
            elif first==1 and second>=8:word('Java Edition logo 10.png','Java 1.8–1.12.1',[17])
            elif first==1:word('Java Edition logo 8.png','Beta 1.8 / Java 1.0–1.7',[13])
        else:
            week=re.fullmatch(r'(\d{2})w(\d{2})([a-z])',token)
            if week:
                key=(int(week[1]),int(week[2]),week[3])
                if key>=(23,14,'a'):word('Java Edition logo 13.png','23w14a 起',[21])
                elif key>=(20,21,'a'):word('Java Edition logo 12.png','20w21a–23w13a',[19])
                elif key>=(17,43,'a'):word('Java Edition logo 11.png','17w43a / Java 1.13–1.15 分支',[18]);out['wordmarks'][-1]['confidence']='history_interval_plus_exact_17w43a_menu_visual'
                elif key>=(17,37,'a'):out['unresolved'].append('java_1_12_2_maintenance_vs_development_branch_needs_exact_proof')
                elif key>=(14,2,'a'):word('Java Edition logo 10.png','14w02a / 1.8 开发分支',[17])
                else:word('Java Edition logo 8.png','早期正式版开发分支',[13])
        if not out['wordmarks']:out['unresolved'].append('exact_special_or_java_branch_wordmark_unverified')
        if out['wordmarks'] and out['wordmarks'][0]['file']=='File:Java Edition logo 13.png':
            icon('Java Edition snapshot icon.png' if channel in {'snapshot','prerelease'} else 'Java Edition icon 2.png','快照应用图标（现行渠道标识）' if channel in {'snapshot','prerelease'} else 'Java 应用图标（现行版别标识）',[],'edition_representative_not_history')
        else:out['unresolved'].append('historical_java_application_icon_unverified')
        return out
    n=numeric(token)
    if n is None or channel not in {'release','beta','preview'}:
        out['unresolved'].append('exact_numeric_identity_or_channel_unverified');return out
    if dev.startswith('edu_'):
        if channel=='preview':
            # The gallery proves this channel asset, but supplies no historical
            # start point: retain an explicit representative scope.
            word('Minecraft Education.svg','教育版（现行渠道标识）',[59]);out['wordmarks'][-1]['confidence']='edition_representative_not_history'
            icon('Minecraft Education Preview icon.png','教育版 Preview（现行渠道标识）',[],'edition_representative_not_history');return out
        if channel=='beta':
            if n==numeric('0.14.2'):word('Minecraft Education Edition.svg','教育版早期开发版',[58]);icon('Education Edition App Store icon.png','教育版早期图标',[58])
            elif n==numeric('1.20.10.0'):word('Minecraft Education.svg','教育版 1.18.45 起',[59]);icon('Minecraft Education icon 2.png','教育版 1.20.10.0 起',[60])
            else:out['unresolved'].append('education_beta_branch_history_unverified')
            return out
        if n>=numeric('1.18.45'):word('Minecraft Education.svg','教育版 1.18.45 起',[59])
        elif n>=numeric('0.14.2'):word('Minecraft Education Edition.svg','旧版 Education Edition',[58])
        if n>=numeric('1.20.12'):icon('Minecraft Education icon 2.png','教育版 1.20.12 起',[60])
        elif n>=numeric('1.18.45'):icon('Minecraft Education App Store icon 1.png','教育版 1.18.45–1.20.11',[59])
        elif n>=numeric('0.14.2'):icon('Education Edition App Store icon.png','教育版早期图标',[58])
        if not out['wordmarks']:out['unresolved'].append('education_earliest_history_unverified')
        return out
    if channel=='preview':
        if n>=numeric('1.20.20.20'):word('Minecraft Preview logo 2.png','Preview 1.20.20.20 起',[38]);icon('Minecraft Preview icon 2.png','Preview 1.20.20.20 起',[38])
        elif n>=numeric('1.18.20.21'):word('Minecraft Preview logo 1.png','早期 Preview',[37]);icon('Minecraft Preview Microsoft Store icon.png','早期 Preview',[37])
        else:out['unresolved'].append('preview_before_documented_introduction')
        return out
    if n>=numeric('1.2.0'):
        if channel=='beta' and n>=numeric('26.40.26'):word('Minecraft Beta logo 2.png','Beta 26.40.26 起',[39])
        elif channel=='beta' and n>=numeric('1.14.0.3'):word('Minecraft Beta logo 1.png','早期 Minecraft Beta',[35])
        elif n>=numeric('1.17.30' if channel=='release' else '1.17.20.22'):word('Minecraft logo 2.svg','基岩版 1.17.30 起',[36])
        else:word('Mclogo.svg','统一 Minecraft 标题',[34])
        boundary='1.20.30' if channel=='release' else '1.20.20.20'
        icon('Bedrock Edition icon 2.png' if n>=numeric(boundary) else 'Bedrock Edition icon 1.png','基岩版新图标' if n>=numeric(boundary) else '基岩版旧图标',[38] if n>=numeric(boundary) else [34]);return out
    if dev=='windows':
        if n>=numeric('1.0.0.1') or (channel=='release' and n>=numeric('1.0.0')):word('Windows 10 Edition logo 2.png','Windows 10 Edition',[32])
        elif n>=numeric('0.16.0'):word('Windows 10 Edition logo 1.png','Windows 10 Edition Beta',[29])
        else:out['unresolved'].append('windows_10_before_documented_wordmark')
        out['unresolved'].append('windows_10_app_icon_not_named_in_history_row');return out
    if dev in {'android','ios'}:
        if n>=numeric('0.7.1'):word('Pocket Edition logo 2.png','携带版游戏内标题',[25,26])
        elif n>=numeric('0.2.0'):word('Pocket Edition logo 1.svg','携带版早期标题',[23,25])
        else:out['unresolved'].append('pocket_demo_vs_full_version_unverified')
        if n>=numeric('0.12.1'):icon('Pocket Edition icon 4.png','携带版 0.12.1 起',[27])
        elif n>=numeric('0.11.0'):icon('Pocket Edition icon 3.png','携带版 0.11 起',[26])
        elif n>=numeric('0.2.0'):icon('Pocket Edition icon 2.png','携带版 0.2 起',[24])
        return out
    out['unresolved'].append('unsupported_platform');return out
