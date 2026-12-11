def pick_place_can(p, object_name, receptacle_name, travel_clearance=0.14, grasp_z_offset=0.018, release_clearance=0.05, min_grasp_width=0.012, max_grasp_width=0.075):
    obs = p.observe()
    ori = obs['orientation']
    can = p.locate(object_name)
    rec = p.locate(receptacle_name)
    cpos = can['position']
    rpos = rec['position']
    can_top = can['top_z']
    rec_top = rec['top_z']
    travel_z = max(can_top, rec_top) + travel_clearance
    grasp_z = max(cpos[2] - 0.01, min(cpos[2] + grasp_z_offset, can_top - 0.012))
    hover = [cpos[0], cpos[1], travel_z]
    grasp = [cpos[0], cpos[1], grasp_z]
    release = [rpos[0], rpos[1], rec_top + release_clearance]
    if obs['opening_command'] < 1.0 or obs['gripper_width'] < 0.07:
        p.gripper(1.0)
    m1 = p.move_to(hover, ori)
    assert m1['ok']
    m2 = p.move_to(grasp, ori)
    assert m2['ok']
    g_close = p.gripper(0.0)
    width = g_close['gripper_width']
    assert min_grasp_width <= width <= max_grasp_width
    m3 = p.move_to(hover, ori)
    assert m3['ok']
    m4 = p.move_to(release, ori)
    assert m4['ok']
    g_release = p.gripper(1.0)
    assert g_release['gripper_width'] > max_grasp_width
    end = p.observe()
    return {'object': object_name, 'receptacle': receptacle_name, 'grasp_width_m': width, 'release_width_m': g_release['gripper_width'], 'grasp_z_m': grasp_z, 'release_z_m': release[2], 'travel_z_m': travel_z, 'steps': end['steps'], 'released_into': receptacle_name}
