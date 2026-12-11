

## 목표 일단 내 손으로 뼈대를 제작해본다.

class Utils:

    def __init__(self, output_dir):
        self.output_dir = output_dir
        self.last_look = None

    def look(self, object_name, images):
        '''
        from the object name, return the xyz coordinates, u have the images as well.
        '''
        from look_perception import look_can
        self.last_look = look_can(object_name, images, self.output_dir)
        return self.last_look["xyz_robot_base_m"]

    def move_to(self, xyz):
        '''
        move the gripper to the xyz coordinate
        this is controlling the robot part.
        '''

        return True

    def grasp(self, object_name):
        '''
        I think just close the gripper
        this is controlling the robot part.

        or we can just going down and then clos the gipper in here.
        '''
        return True

    def place(self, object_name):
        '''
        place the object in the basket
        Loose the gripper in here.
        '''
        return True

    def state(self):
        return self.object_name

def main(task: str = "look at the tomato can", *, output_dir=None, init_id=0):

    '''
    1. Detect the object
    2. Move to the object (자세하게 거기 위로 움직여서 내려가야된다 뭐 이렇게 해야하나? 이거 디테일 들어가야되나?)
    3. Grasp the object
    4. Detect the basket
    5. Move to the basket
    6. Place the object in the basket

    '''
    # 이번 단계는 1번 look만 실행한다. 나머지 집기 흐름은 위의 설계 메모다.
    import json
    from pathlib import Path
    from datetime import datetime
    from look_perception import LiberoCamera

    output = Path(output_dir or Path(__file__).parent / "look_runs" /
                  datetime.now().strftime("%Y%m%d-%H%M%S"))
    output.mkdir(parents=True, exist_ok=False)
    utils = Utils(output)
    object = "tomato_can"
    with LiberoCamera(init_id=init_id) as camera:
        images = camera.capture(output)  # RGB + metric depth + camera/base calibration
        can_xyz = utils.look(object, images)
        evaluation = camera.evaluate(utils.last_look, output)  # 채점 전용, look 입력 아님
    print(json.dumps({"xyz_robot_base_m": can_xyz, "output": str(output),
                      "evaluation": evaluation}, indent=2, ensure_ascii=False))
    return can_xyz


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="LIBERO look only: zero robot control steps")
    parser.add_argument("--output")
    parser.add_argument("--init", type=int, default=0)
    args = parser.parse_args()
    main(output_dir=args.output, init_id=args.init)
