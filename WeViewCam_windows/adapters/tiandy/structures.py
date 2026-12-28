# -*- coding: utf-8 -*-
"""Tiandy NetSDK V5.5 structures/constants (from HeaderFile/NetClientTypes.h,
net_sdk_types.h, GlobalTypes.h, ActionControl.h of EN-NetSDK Windows64)."""
import ctypes

# PTZ action codes (ActionControl.h general function set)
MOVE_UP, MOVE_UP_STOP = 1, 2
MOVE_DOWN, MOVE_DOWN_STOP = 3, 4
MOVE_LEFT, MOVE_LEFT_STOP = 5, 6
MOVE_RIGHT, MOVE_RIGHT_STOP = 7, 8
MOVE_UP_LEFT, MOVE_UP_LEFT_STOP = 9, 10
MOVE_UP_RIGHT, MOVE_UP_RIGHT_STOP = 11, 12
MOVE_DOWN_LEFT, MOVE_DOWN_LEFT_STOP = 13, 14
MOVE_DOWN_RIGHT, MOVE_DOWN_RIGHT_STOP = 15, 16
ZOOM_BIG, ZOOM_BIG_STOP = 31, 32
ZOOM_SMALL, ZOOM_SMALL_STOP = 33, 34
FOCUS_FAR, FOCUS_FAR_STOP = 35, 36
FOCUS_NEAR, FOCUS_NEAR_STOP = 37, 38
IRIS_OPEN, IRIS_OPEN_STOP = 39, 40
IRIS_CLOSE, IRIS_CLOSE_STOP = 41, 42

# Playback control codes (NetClientTypes.h PLAY_CONTROL_*)
PLAY_CONTROL_PLAY = 1
PLAY_CONTROL_PAUSE = 2
PLAY_CONTROL_SEEK = 3
PLAY_CONTROL_FAST_FORWARD = 4
PLAY_CONTROL_SLOW_FORWARD = 5
PLAY_CONTROL_GET_PROCESS = 7
PLAY_CONTROL_STEPFORWARD = 12

DOWNLOAD_CMD_FILE = 0
DOWNLOAD_CMD_TIMESPAN = 1
PLAYBACK_TYPE_TIME = 2


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class CLIENTINFO(ctypes.Structure):
    """NetClientTypes.h CLIENTINFO; channel numbers begin from 0."""
    _fields_ = [
        ("m_iServerID", ctypes.c_int),
        ("m_iChannelNo", ctypes.c_int),
        ("m_cNetFile", ctypes.c_char * 255),
        ("m_cRemoteIP", ctypes.c_char * 16),
        ("m_iNetMode", ctypes.c_int),      # 1 TCP, 2 UDP, 3 multicast
        ("m_iTimeout", ctypes.c_int),
        ("m_iTTL", ctypes.c_int),
        ("m_iBufferCount", ctypes.c_int),
        ("m_iDelayNum", ctypes.c_int),
        ("m_iDelayTime", ctypes.c_int),
        ("m_iStreamNO", ctypes.c_int),
        ("m_iFlag", ctypes.c_int),
        ("m_iPosition", ctypes.c_int),
        ("m_iSpeed", ctypes.c_int),
    ]


class NVS_FILE_TIME(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ushort) for n in
                ("iYear", "iMonth", "iDay", "iHour", "iMinute", "iSecond")]


class RawFrameNotifyInfo(ctypes.Structure):
    _fields_ = [("pcbkRawFrameNotify", ctypes.c_void_p),
                ("pUserData", ctypes.c_void_p),
                ("iForbidDecodeEnable", ctypes.c_int)]


class PlayerParam(ctypes.Structure):
    """NetClientTypes.h PlayerParam (iSize must be set)."""
    _fields_ = [
        ("iSize", ctypes.c_int),
        ("strFileName", ctypes.c_char * 128),
        ("iLogonID", ctypes.c_int),
        ("iChannNo", ctypes.c_int),
        ("tBeginTime", NVS_FILE_TIME),
        ("tEndTime", NVS_FILE_TIME),
        ("iPlayerType", ctypes.c_int),
        ("cLocalFilename", ctypes.c_char * 256),
        ("iPosition", ctypes.c_int),
        ("iSpeed", ctypes.c_int),
        ("iIFrame", ctypes.c_int),
        ("iReqMode", ctypes.c_int),
        ("iRemoteFileLen", ctypes.c_int),
        ("iVodTransEnable", ctypes.c_int),
        ("iVodTransVideoSize", ctypes.c_int),
        ("iVodTransFrameRate", ctypes.c_int),
        ("iVodTransStreamRate", ctypes.c_int),
        ("tRawNotifyInfo", RawFrameNotifyInfo),
        ("iFileAttr", ctypes.c_int),
        ("iPlaybackDirection", ctypes.c_int),
        ("iVideoRenderFlag", ctypes.c_int),
        ("m_iBitRateFlag", ctypes.c_int),
        ("iFilterEnable", ctypes.c_int),
        ("m_RecTypeStyle", ctypes.c_int),
        ("m_RecTypeSub0", ctypes.c_int),
        ("m_iDiskGroup", ctypes.c_int),
    ]
